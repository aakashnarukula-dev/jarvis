"""Hermetic tests for deeper-memory: FTS5 session search, the dreaming
Consolidator, and the dialectic user-model narrative.

All state lives under pytest's ``tmp_path`` and a FAKE router — nothing touches
the real ~/.jarvis data and no network/LLM is hit.
"""
from __future__ import annotations

import json

import pytest

from jarvis import config as jconfig
from jarvis.config import Config
from jarvis.consolidation import Consolidator
from jarvis.memory import Memory
from jarvis.usermodel import UserModel


# --------------------------------------------------------------------------- #
# Fakes / fixtures
# --------------------------------------------------------------------------- #
class FakeRouter:
    """Returns a fixed (or callable) chat reply; records calls + hard flag."""

    def __init__(self, content) -> None:
        self.content = content
        self.calls = 0
        self.last_hard = None

    def chat(self, messages, tools=None, hard=False):
        self.calls += 1
        self.last_hard = hard
        content = self.content() if callable(self.content) else self.content
        return {"content": content, "tool_calls": [], "model": "fake"}


@pytest.fixture
def config(tmp_path, monkeypatch):
    # Point HOME at tmp so UserModel JSON files never hit real ~/.jarvis.
    monkeypatch.setattr(jconfig, "HOME", tmp_path)
    return Config(cheap_model="fake", strong_model="fake",
                  memory_db=tmp_path / "memory.db")


@pytest.fixture
def mem(config):
    return Memory(config)


# --------------------------------------------------------------------------- #
# FTS5 cross-session search
# --------------------------------------------------------------------------- #
def test_fts_is_enabled_in_this_build(mem):
    assert mem.fts is True  # sqlite ships FTS5; sanity-check the index built


def test_search_sessions_returns_matches_newest_first(mem):
    mem.add_message("user", "lets talk about the fintech startup idea")
    mem.add_message("assistant", "the fintech payments market is crowded")
    mem.add_message("user", "i need a strong coffee this morning")
    mem.add_message("user", "back to fintech: what about compliance costs")

    hits = mem.search_sessions("fintech")
    contents = [h["content"] for h in hits]
    assert "i need a strong coffee this morning" not in contents
    assert all("fintech" in c.lower() for c in contents)
    # newest matching turn first
    assert contents[0] == "back to fintech: what about compliance costs"
    assert len(contents) == 3


def test_search_sessions_respects_k(mem):
    for i in range(5):
        mem.add_message("user", f"deploy note number {i} about kubernetes")
    hits = mem.search_sessions("kubernetes", k=2)
    assert len(hits) == 2


def test_search_sessions_prefix_match(mem):
    mem.add_message("user", "scheduling the consolidation pass tonight")
    hits = mem.search_sessions("consolid")  # prefix term
    assert any("consolidation" in h["content"] for h in hits)


def test_search_sessions_punctuation_query_does_not_crash(mem):
    mem.add_message("user", "what about the API key (the secret one)?")
    hits = mem.search_sessions('"API" key? (secret):^*')
    assert any("api key" in h["content"].lower() for h in hits)


def test_search_sessions_empty_query_returns_empty(mem):
    mem.add_message("user", "anything")
    assert mem.search_sessions("   ") == []


def test_search_sessions_like_fallback_matches_fts(config):
    """With FTS forced off, LIKE fallback returns the same logical results."""
    mem = Memory(config)
    mem.add_message("user", "the fintech idea is promising")
    mem.add_message("user", "coffee break now")
    mem.fts = False  # simulate a sqlite build without FTS5
    hits = mem.search_sessions("fintech")
    assert len(hits) == 1
    assert hits[0]["content"] == "the fintech idea is promising"


def test_existing_memory_api_unbroken(mem):
    """The deeper-memory changes must not break the legacy Memory surface."""
    mem.add_message("user", "first")
    mem.add_message("assistant", "second")
    assert mem.recent(2) == [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "second"},
    ]
    mem.add_fact("the user prefers dark mode in the editor")
    assert mem.search("dark mode editor") == [
        "the user prefers dark mode in the editor"
    ]
    mem.set_pref("theme", "dark")
    assert mem.get_pref("theme") == "dark"


def test_fts_migration_backfills_preexisting_db(config):
    """Opening a DB that already has messages builds + backfills the FTS index."""
    m1 = Memory(config)
    m1.add_message("user", "legacy turn about migrations")
    # Drop the FTS table to simulate a pre-FTS database on disk, then reopen.
    m1.db.execute("DROP TABLE IF EXISTS messages_fts")
    m1.db.commit()
    m1.db.close()

    m2 = Memory(config)  # __init__ should recreate + backfill from messages
    assert m2.fts is True
    hits = m2.search_sessions("migrations")
    assert any("migrations" in h["content"] for h in hits)


# --------------------------------------------------------------------------- #
# Consolidator ("dreaming")
# --------------------------------------------------------------------------- #
def _seed_recurring(mem):
    # "use dark mode" recurs -> high-signal; coffee is transient chatter.
    mem.add_message("user", "please use dark mode")
    mem.add_message("assistant", "ok")
    mem.add_message("user", "grab a coffee")
    mem.add_message("user", "seriously, use dark mode everywhere")


def test_consolidator_promotes_recurring_fact(config, mem):
    _seed_recurring(mem)
    router = FakeRouter('{"facts": ["User consistently prefers dark mode"]}')
    rep = Consolidator(config, router, mem).run()

    assert rep["facts_promoted"] == 1
    assert router.last_hard is False  # cheap/local model for background work
    rows = mem.db.execute(
        "SELECT text, kind FROM facts WHERE kind = 'consolidated'"
    ).fetchall()
    assert ("User consistently prefers dark mode", "consolidated") in rows


def test_consolidator_is_idempotent(config, mem):
    _seed_recurring(mem)
    router = FakeRouter('{"facts": ["User consistently prefers dark mode"]}')

    first = Consolidator(config, router, mem).run()
    assert first["facts_promoted"] == 1

    # Re-running over the same memory promotes nothing new (dedupe).
    second = Consolidator(config, router, mem).run()
    assert second["facts_promoted"] == 0

    count = mem.db.execute(
        "SELECT COUNT(*) FROM facts WHERE kind = 'consolidated'"
    ).fetchone()[0]
    assert count == 1


def test_consolidator_dedupes_against_existing_non_consolidated_fact(config, mem):
    _seed_recurring(mem)
    mem.add_fact("user prefers dark mode", kind="fact")  # same idea, different words/order
    # Model returns a token-equivalent statement -> should be treated as dup.
    router = FakeRouter('{"facts": ["dark mode prefers user"]}')
    rep = Consolidator(config, router, mem).run()
    assert rep["facts_promoted"] == 0


def test_consolidator_empty_memory_does_not_call_router(config, mem):
    router = FakeRouter('{"facts": ["nope"]}')
    rep = Consolidator(config, router, mem).run()
    assert rep == {"facts_promoted": 0, "narrative_updated": False, "considered": 0}
    assert router.calls == 0


def test_consolidator_junk_router_output_promotes_nothing(config, mem):
    _seed_recurring(mem)
    router = FakeRouter("sorry, I can't do that")
    rep = Consolidator(config, router, mem).run()
    assert rep["facts_promoted"] == 0


def test_consolidator_never_raises_on_router_exception(config, mem):
    _seed_recurring(mem)

    class Boom:
        def chat(self, messages, tools=None, hard=False):
            raise RuntimeError("router down")

    rep = Consolidator(config, Boom(), mem).run()
    assert rep["facts_promoted"] == 0


def test_consolidator_respects_max_promote(config, mem):
    _seed_recurring(mem)
    router = FakeRouter(
        '{"facts": ["fact a", "fact b", "fact c", "fact d"]}'
    )
    rep = Consolidator(config, router, mem, max_promote=2).run()
    assert rep["facts_promoted"] == 2


def test_consolidator_refreshes_user_narrative(config, mem):
    _seed_recurring(mem)
    mem.add_fact("user is a backend engineer", kind="fact")
    fact_router = FakeRouter('{"facts": ["User consistently prefers dark mode"]}')
    narrative_router = FakeRouter(
        '{"narrative": "A backend engineer who prefers dark mode everywhere."}'
    )
    um = UserModel(config, narrative_router)

    rep = Consolidator(config, fact_router, mem, usermodel=um).run()
    assert rep["narrative_updated"] is True
    assert "backend engineer" in um.narrative().lower()


# --------------------------------------------------------------------------- #
# Dialectic user model
# --------------------------------------------------------------------------- #
def test_describe_user_returns_card_from_fake_evidence(config, mem):
    mem.add_fact("user lives in Berlin", kind="fact")
    mem.add_message("user", "I mostly code late at night in vim")
    router = FakeRouter(
        '{"narrative": "A Berlin-based engineer who codes late at night in vim."}'
    )
    um = UserModel(config, router)

    narrative = um.describe_user(mem)
    assert "berlin" in narrative.lower()
    assert router.last_hard is False
    # persisted to a sibling file, NOT mixed into the structured card
    assert um.narrative() == narrative
    assert json.loads(um.narrative_path.read_text())["narrative"] == narrative
    assert "narrative" not in um.load()  # card shape unchanged


def test_describe_user_no_evidence_returns_prior_narrative(config, mem):
    router = FakeRouter('{"narrative": "should not be written"}')
    um = UserModel(config, router)
    # empty card + empty memory -> no LLM call, returns "" and writes nothing
    assert um.describe_user(mem) == ""
    assert router.calls == 0
    assert not um.narrative_path.exists()


def test_describe_user_never_raises_on_router_exception(config, mem):
    mem.add_fact("user uses macOS", kind="fact")

    class Boom:
        def chat(self, messages, tools=None, hard=False):
            raise RuntimeError("router down")

    um = UserModel(config, Boom())
    assert um.describe_user(mem) == ""  # prior narrative ("") returned, no crash


def test_summary_still_works_alongside_narrative(config):
    """Adding the dialectic narrative must not break the legacy summary()."""
    card = {
        "preferences": ["concise answers"], "goals": ["ship v1"],
        "style": "terse", "working_patterns": [], "open_questions": [],
        "contradictions": [], "facts": ["uses macOS"],
    }
    router = FakeRouter(json.dumps(card))
    um = UserModel(config, router)
    um.update([{"role": "user", "content": "keep it short"}])

    summary = UserModel(config, FakeRouter("")).summary()
    assert summary.startswith("User model")
    assert "concise answers" in summary

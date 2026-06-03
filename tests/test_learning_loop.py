"""Hermetic unit tests for the self-improving learning loop.

No real LLM, no real DB, no ~/.jarvis touched — everything is fakes + tmp_path.
"""

from __future__ import annotations

import json

import pytest

from jarvis import curator_gc as curator_gc_mod
from jarvis.curator import SkillUsage
from jarvis.curator_gc import Curator
from jarvis.learning_loop import BackgroundReview

_DAY = 86400.0
NOW = 1_700_000_000.0


# --------------------------------------------------------------------------- #
# Fakes                                                                        #
# --------------------------------------------------------------------------- #

class FakeRouter:
    """Returns a canned JSON decision; records the messages it was handed."""

    def __init__(self, decision: dict | str | None):
        if decision is None:
            self._content = ""
        elif isinstance(decision, str):
            self._content = decision
        else:
            self._content = json.dumps(decision)
        self.calls: list[list[dict]] = []

    def chat(self, messages, tools=None, hard=False):
        self.calls.append(messages)
        return {"content": self._content, "tool_calls": [], "model": "fake"}


class FakeMemory:
    def __init__(self):
        self.facts: list[str] = []

    def add_fact(self, text, kind="fact"):
        self.facts.append(text)


class FakeSkills:
    """In-memory SkillManager double: save() upserts, all()/relevant() read."""

    def __init__(self, seed: list[dict] | None = None):
        self._by_name: dict[str, dict] = {}
        for s in seed or []:
            self._by_name[s["name"]] = dict(s)
        self.saves: list[tuple[str, str, str]] = []

    def save(self, name, description, code):
        try:
            compile(code, name, "exec")
        except SyntaxError:
            return False
        self.saves.append((name, description, code))
        self._by_name[name] = {"name": name, "description": description, "code": code}
        return True

    def all(self):
        return [dict(v) for v in self._by_name.values()]

    def relevant(self, query, k=3):
        q = set(query.lower().split())
        scored = []
        for s in self._by_name.values():
            hay = f"{s['name']} {s.get('description','')}".lower().split()
            score = len(q & set(hay))
            if score:
                scored.append((score, s))
        scored.sort(key=lambda r: r[0], reverse=True)
        return [dict(s) for _, s in scored[:k]]


# --------------------------------------------------------------------------- #
# BackgroundReview                                                             #
# --------------------------------------------------------------------------- #

def test_saves_skill_on_reusable_procedure_with_correction():
    router = FakeRouter({
        "skill": {
            "name": "slugify",
            "description": "turn a title into a url slug",
            "code": "def slugify(t):\n    return t.lower().replace(' ', '-')\n",
        },
        "patch_skill": None,
        "fact": None,
    })
    mem, skills = FakeMemory(), FakeSkills()
    review = BackgroundReview(router, mem, skills)

    transcript = [
        {"role": "user", "content": "make a url slug from 'Hello World' — and stop "
                                    "adding trailing punctuation like you did before"},
        {"role": "assistant", "content": "Here's a slug helper..."},
        {"role": "user", "content": "yes, remember that approach"},
    ]
    out = review.review(
        "make a url slug from a title, and stop adding trailing punctuation",
        transcript,
        "hello-world",
    )

    assert out["skill"] == "slugify"
    assert ("slugify" in {s[0] for s in skills.saves})
    assert router.calls, "the LLM pass should have run for a substantive correction"


def test_prefers_patching_existing_skill_over_new():
    seed = [{"name": "slugify", "description": "old slug helper", "code": "x = 1\n"}]
    router = FakeRouter({
        "skill": {"name": "slugify_v2", "description": "new", "code": "y = 2\n"},
        "patch_skill": {
            "name": "slugify",
            "description": "improved slug helper",
            "code": "def slugify(t):\n    return t.strip().lower().replace(' ', '-')\n",
        },
        "fact": None,
    })
    mem, skills = FakeMemory(), FakeSkills(seed)
    review = BackgroundReview(router, mem, skills)

    out = review.review(
        "improve the slugify skill, always strip whitespace first",
        [{"role": "user", "content": "always strip whitespace in slugify"},
         {"role": "assistant", "content": "updated"},
         {"role": "user", "content": "good"}],
        "done",
    )

    assert out["patched"] == "slugify"
    assert out["skill"] is None  # patch wins; no duplicate new skill
    saved_names = [s[0] for s in skills.saves]
    assert "slugify" in saved_names and "slugify_v2" not in saved_names


def test_patch_to_unknown_name_is_rejected():
    # A "patch" that targets a non-existent skill must not silently create one.
    router = FakeRouter({
        "skill": None,
        "patch_skill": {"name": "ghost", "description": "x", "code": "z = 1\n"},
        "fact": None,
    })
    mem, skills = FakeMemory(), FakeSkills()
    review = BackgroundReview(router, mem, skills)
    out = review.review(
        "please always do the ghost thing from now on",
        [{"role": "user", "content": "always do the ghost thing"},
         {"role": "assistant", "content": "ok"},
         {"role": "user", "content": "from now on remember it"}],
        "ok",
    )
    assert out["patched"] is None
    assert skills.saves == []


def test_saves_fact_for_stated_preference():
    router = FakeRouter({
        "skill": None,
        "patch_skill": None,
        "fact": "User prefers concise replies — keep answers under three sentences.",
    })
    mem, skills = FakeMemory(), FakeSkills()
    review = BackgroundReview(router, mem, skills)

    out = review.review(
        "you're too verbose, keep it concise from now on",
        [{"role": "user", "content": "you're too verbose"},
         {"role": "assistant", "content": "noted"}],
        "Got it.",
    )

    assert out["fact"] and "concise" in out["fact"].lower()
    assert mem.facts and "concise" in mem.facts[0].lower()


def test_does_nothing_on_trivial_chitchat():
    router = FakeRouter({"skill": None, "patch_skill": None, "fact": None})
    mem, skills = FakeMemory(), FakeSkills()
    review = BackgroundReview(router, mem, skills)

    out = review.review("hi", [{"role": "user", "content": "hi"}], "Hello!")

    assert out == {"skill": None, "patched": None, "fact": None, "skipped": "trivial"}
    assert router.calls == []  # cheap: no LLM call for chit-chat
    assert mem.facts == [] and skills.saves == []


def test_environment_failure_is_not_memorialized_as_fact():
    router = FakeRouter({
        "skill": None,
        "patch_skill": None,
        "fact": "The weather API key is missing so the tool doesn't work.",
    })
    mem, skills = FakeMemory(), FakeSkills()
    review = BackgroundReview(router, mem, skills)
    out = review.review(
        "why did the weather command fail just now, it seems broken",
        [{"role": "user", "content": "why did weather fail, seems broken"},
         {"role": "assistant", "content": "the api key is missing"},
         {"role": "user", "content": "ok"}],
        "It failed because the API key is missing.",
    )
    assert out["fact"] is None
    assert mem.facts == []


def test_review_never_raises_on_bad_router():
    class BoomRouter:
        def chat(self, *a, **k):
            raise RuntimeError("model exploded")

    review = BackgroundReview(BoomRouter(), FakeMemory(), FakeSkills())
    out = review.review(
        "always summarize emails for me from now on",
        [{"role": "user", "content": "always summarize emails from now on"},
         {"role": "assistant", "content": "ok"},
         {"role": "user", "content": "thanks"}],
        "ok",
    )
    # Fail-soft: structured report, no exception.
    assert out["skipped"] == "exception"


def test_unparseable_llm_output_is_safe():
    review = BackgroundReview(FakeRouter("not json at all"), FakeMemory(), FakeSkills())
    out = review.review(
        "always cc my boss on summaries from now on",
        [{"role": "user", "content": "always cc my boss from now on"},
         {"role": "assistant", "content": "ok"},
         {"role": "user", "content": "good"}],
        "ok",
    )
    assert out["skipped"] == "unparseable"


def test_invalid_skill_code_is_not_saved():
    router = FakeRouter({
        "skill": {"name": "broken", "description": "x", "code": "def oops(\n"},
        "patch_skill": None,
        "fact": None,
    })
    mem, skills = FakeMemory(), FakeSkills()
    review = BackgroundReview(router, mem, skills)
    out = review.review(
        "always use the broken helper from now on please",
        [{"role": "user", "content": "always use the broken helper from now on"},
         {"role": "assistant", "content": "ok"},
         {"role": "user", "content": "great"}],
        "ok",
    )
    assert out["skill"] is None
    assert skills.saves == []


def test_idempotent_double_review_does_not_duplicate_skill():
    spec = {
        "skill": {"name": "fmt_date", "description": "format a date",
                  "code": "def fmt_date(d):\n    return d.isoformat()\n"},
        "patch_skill": None, "fact": None,
    }
    mem, skills = FakeMemory(), FakeSkills()
    review = BackgroundReview(FakeRouter(spec), mem, skills)
    args = (
        "always format dates as iso from now on",
        [{"role": "user", "content": "always format dates as iso from now on"},
         {"role": "assistant", "content": "ok"},
         {"role": "user", "content": "good"}],
        "ok",
    )
    review.review(*args)
    review.review(*args)
    # Upsert-by-name: exactly one stored skill named fmt_date.
    assert sum(1 for s in skills.all() if s["name"] == "fmt_date") == 1


# --------------------------------------------------------------------------- #
# Curator (skill-library GC)                                                   #
# --------------------------------------------------------------------------- #

@pytest.fixture
def usage(tmp_path):
    return SkillUsage(tmp_path / "usage.json")


def _curator(tmp_path, skills, usage, **kw):
    kw.setdefault("archive_path", tmp_path / "gc_archive.json")
    return Curator(skills, usage, **kw)


def test_curator_archives_stale_agent_skill(tmp_path, usage):
    skills = FakeSkills([
        {"name": "fresh", "description": "a", "code": "a = 1\n"},
        {"name": "stale", "description": "b", "code": "b = 2\n"},
    ])
    usage.record_use("fresh", NOW)
    usage.record_use("stale", NOW - 60 * _DAY)

    cur = _curator(tmp_path, skills, usage)
    report = cur.run(now_ts=NOW, stale_days=30)

    assert report["archived"] == ["stale"]
    assert report["active"] == ["fresh"]
    assert cur.is_archived("stale")
    # NEVER deletes: the source library still has both skills.
    assert {s["name"] for s in skills.all()} == {"fresh", "stale"}


def test_curator_archive_snapshot_is_restorable(tmp_path, usage):
    skills = FakeSkills([{"name": "stale", "description": "b",
                          "code": "def f():\n    return 42\n"}])
    usage.record_use("stale", NOW - 100 * _DAY)
    cur = _curator(tmp_path, skills, usage)
    cur.run(now_ts=NOW, stale_days=30)

    manifest = json.loads((tmp_path / "gc_archive.json").read_text())
    assert manifest["stale"]["code"] == "def f():\n    return 42\n"
    assert manifest["stale"]["reason"] == "stale"

    restored = cur.restore("stale")
    assert restored["code"] == "def f():\n    return 42\n"
    assert not cur.is_archived("stale")  # popped out of the manifest on restore


def test_curator_never_archives_protected_bundled_skill(tmp_path, usage):
    skills = FakeSkills([{"name": "bundled_core", "description": "x", "code": "x=1\n"}])
    usage.record_use("bundled_core", NOW - 365 * _DAY)  # ancient but protected
    cur = _curator(tmp_path, skills, usage, protected={"bundled_core"})
    report = cur.run(now_ts=NOW, stale_days=30)

    assert report["archived"] == []
    assert report["protected"] == ["bundled_core"]
    assert not cur.is_archived("bundled_core")


def test_curator_protect_regex(tmp_path, usage):
    skills = FakeSkills([{"name": "pack__builtin", "description": "x", "code": "x=1\n"}])
    usage.record_use("pack__builtin", NOW - 365 * _DAY)
    cur = _curator(tmp_path, skills, usage, protect=[r"^pack__"])
    report = cur.run(now_ts=NOW, stale_days=30)
    assert report["archived"] == []
    assert "pack__builtin" in report["protected"]


def test_curator_consolidates_obvious_duplicates(tmp_path, usage):
    code = "def slug(t):\n    return t.lower()\n"
    skills = FakeSkills([
        {"name": "slug_a", "description": "older", "code": code},
        {"name": "slug_b", "description": "newer dup", "code": code},
    ])
    # Both are recently used so neither is stale; only duplication should fire.
    usage.record_use("slug_a", NOW - 1 * _DAY)
    usage.record_use("slug_b", NOW)  # more recent -> survivor
    cur = _curator(tmp_path, skills, usage)
    report = cur.run(now_ts=NOW, stale_days=30)

    assert report["consolidated"] == ["slug_a"]      # older duplicate archived
    assert cur.is_archived("slug_a")
    assert not cur.is_archived("slug_b")             # survivor kept
    assert "slug_b" in report["active"]


def test_curator_is_noop_safe_on_empty_library(tmp_path, usage):
    cur = _curator(tmp_path, FakeSkills(), usage)
    report = cur.run(now_ts=NOW)
    assert report == {
        "active": [], "archived": [], "consolidated": [],
        "protected": [], "skipped": False,
    }
    assert not (tmp_path / "gc_archive.json").exists()  # nothing written


def test_curator_does_not_raise_when_skills_backend_breaks(tmp_path, usage):
    class BoomSkills:
        def all(self):
            raise RuntimeError("db gone")

    cur = _curator(tmp_path, BoomSkills(), usage)
    report = cur.run(now_ts=NOW)
    assert report["skipped"] is True


def test_curator_archive_accumulates_and_is_idempotent(tmp_path, usage):
    skills = FakeSkills([{"name": "stale", "description": "b", "code": "b=2\n"}])
    usage.record_use("stale", NOW - 100 * _DAY)
    cur = _curator(tmp_path, skills, usage)
    cur.run(now_ts=NOW, stale_days=30)
    first = json.loads((tmp_path / "gc_archive.json").read_text())
    # Re-running keeps the original snapshot (idempotent, no churn).
    cur.run(now_ts=NOW + 10 * _DAY, stale_days=30)
    second = json.loads((tmp_path / "gc_archive.json").read_text())
    assert first == second


def test_module_run_helper(tmp_path, usage):
    skills = FakeSkills([{"name": "stale", "description": "b", "code": "b=2\n"}])
    usage.record_use("stale", NOW - 100 * _DAY)
    report = curator_gc_mod.run(
        skills, usage, archive_path=tmp_path / "gc_archive.json",
        now_ts=NOW, stale_days=30,
    )
    assert report["archived"] == ["stale"]

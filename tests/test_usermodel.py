from __future__ import annotations

import json

import pytest

from jarvis import config as jconfig
from jarvis.config import Config
from jarvis.usermodel import UserModel


class FakeRouter:
    """Returns a fixed JSON card (as chat content), recording calls."""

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
    monkeypatch.setattr(jconfig, "HOME", tmp_path)
    return Config(cheap_model="fake", strong_model="fake",
                  memory_db=tmp_path / "mem.db")


def _card_json(**over):
    base = {
        "preferences": ["concise answers", "dark mode"],
        "goals": ["ship jarvis v1"],
        "style": "terse, code-first",
        "working_patterns": ["late-night coding"],
        "open_questions": ["which DB?"],
        "contradictions": [],
        "facts": ["uses macOS"],
    }
    base.update(over)
    return json.dumps(base)


def test_update_parses_persists_and_uses_cheap_model(config, tmp_path):
    router = FakeRouter(_card_json())
    um = UserModel(config, router)

    card = um.update([{"role": "user", "content": "keep it short, dark mode pls"}])

    assert router.calls == 1
    assert router.last_hard is False  # cheap/local model
    assert "concise answers" in card["preferences"]
    assert card["goals"] == ["ship jarvis v1"]
    assert card["style"] == "terse, code-first"

    # persisted to ~/.jarvis/user_card.json (HOME monkeypatched to tmp_path)
    on_disk = json.loads((tmp_path / "user_card.json").read_text())
    assert on_disk["facts"] == ["uses macOS"]


def test_load_round_trips(config):
    router = FakeRouter(_card_json())
    um = UserModel(config, router)
    written = um.update([{"role": "user", "content": "hi"}])

    reloaded = UserModel(config, FakeRouter("")).load()
    assert reloaded == written


def test_second_update_merges_additively_without_duplicates(config):
    first = FakeRouter(_card_json(preferences=["concise answers"], goals=["goal A"]))
    um = UserModel(config, first)
    um.update([{"role": "user", "content": "first"}])

    # second derivation repeats one pref and adds a new one + a new goal
    second = FakeRouter(_card_json(
        preferences=["concise answers", "vim keybindings"],
        goals=["goal B"],
    ))
    merged = UserModel(config, second).update([{"role": "user", "content": "second"}])

    assert merged["preferences"] == ["concise answers", "vim keybindings"]
    assert sorted(merged["goals"]) == ["goal A", "goal B"]
    # no duplicate entries anywhere
    assert len(merged["preferences"]) == len(set(merged["preferences"]))


def test_summary_includes_preferences_and_goals(config):
    UserModel(config, FakeRouter(_card_json())).update([{"role": "user", "content": "x"}])

    summary = UserModel(config, FakeRouter("")).summary()
    assert summary.startswith("User model")
    assert "concise answers" in summary
    assert "ship jarvis v1" in summary
    # contradictions/open-questions surface under a watch list
    assert "watch" in summary and "which DB?" in summary


def test_summary_empty_when_no_card(config):
    assert UserModel(config, FakeRouter("")).summary() == ""


def test_missing_file_tolerated(config, tmp_path):
    assert not (tmp_path / "user_card.json").exists()
    card = UserModel(config, FakeRouter("")).load()
    assert card == {
        "preferences": [], "goals": [], "style": "", "working_patterns": [],
        "open_questions": [], "contradictions": [], "facts": [],
    }


def test_corrupt_file_tolerated(config, tmp_path):
    (tmp_path / "user_card.json").write_text("{not json at all")
    card = UserModel(config, FakeRouter("")).load()
    assert card["preferences"] == [] and card["style"] == ""


def test_router_junk_leaves_card_unchanged(config):
    # seed a real card first
    UserModel(config, FakeRouter(_card_json())).update([{"role": "user", "content": "x"}])
    before = UserModel(config, FakeRouter("")).load()

    junk = UserModel(config, FakeRouter("no json here, sorry"))
    after = junk.update([{"role": "user", "content": "more"}])

    assert after == before  # unparseable -> unchanged


def test_update_never_raises_on_router_exception(config):
    class Boom:
        def chat(self, messages, tools=None, hard=False):
            raise RuntimeError("router down")

    um = UserModel(config, Boom())
    # seeded empty; should return the (empty) current card without raising
    card = um.update([{"role": "user", "content": "x"}])
    assert card == UserModel(config, FakeRouter("")).load()

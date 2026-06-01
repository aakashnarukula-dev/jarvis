from __future__ import annotations

import pytest

from jarvis.config import Config
from jarvis.learning import Reflection, SkillLibrary


class FakeRouter:
    """Returns a fixed reflection reply (or empty to force the fallback)."""

    def __init__(self, content: str) -> None:
        self.content = content
        self.calls = 0

    def chat(self, messages, tools=None, hard=False):
        self.calls += 1
        return {"content": self.content, "tool_calls": [], "model": "fake"}


def _config(tmp_path):
    return Config(
        cheap_model="fake", strong_model="fake",
        memory_db=tmp_path / "mem.db",
    )


_REPLY = (
    "SUMMARY: Wrote and ran the failing test, then fixed the bug.\n"
    "WORKED: reproduced first; small commits\n"
    "FAILED: chased a red herring in the logger\n"
    "PLAYBOOK: 1) reproduce 2) write a test 3) fix 4) rerun"
)


def test_reflect_parses_sections_and_persists(tmp_path):
    config = _config(tmp_path)
    router = FakeRouter(_REPLY)
    ref = Reflection(config, router)

    transcript = [
        {"role": "user", "content": "fix the crash"},
        {"role": "assistant", "content": "patched it"},
    ]
    result = ref.reflect("fix the crash in parser", transcript, "success")

    assert router.calls == 1
    assert result["summary"].startswith("Wrote and ran")
    assert "reproduced first" in result["worked"]
    assert "red herring" in result["failed"]
    assert "reproduce" in result["playbook"]

    # persisted and recallable on a fresh instance
    recalled = Reflection(config, router).recall("fix the parser crash")
    assert recalled and recalled[0]["task"] == "fix the crash in parser"


def test_reflect_falls_back_when_router_empty(tmp_path):
    config = _config(tmp_path)
    ref = Reflection(config, FakeRouter(""))

    result = ref.reflect("deploy the site", [{"role": "user", "content": "go"}],
                         "failed")

    assert "deploy the site" in result["summary"]
    assert result["playbook"]  # heuristic still produces guidance
    assert "failed" in result["failed"]


def test_recall_ranks_by_overlap_and_respects_k(tmp_path):
    config = _config(tmp_path)
    ref = Reflection(config, FakeRouter(_REPLY))

    ref.reflect("write python tests for the parser", [], "success")
    ref.reflect("deploy the website to production", [], "success")
    ref.reflect("write python tests for the router", [], "success")

    hits = ref.recall("write python tests", k=2)
    assert len(hits) == 2
    assert all("python tests" in h["task"] for h in hits)

    assert ref.recall("completely unrelated zzz") == []


def test_recall_empty_task_returns_nothing(tmp_path):
    config = _config(tmp_path)
    ref = Reflection(config, FakeRouter(_REPLY))
    ref.reflect("something", [], "success")
    assert ref.recall("   ") == []


def test_add_skill_good_code_is_stored_and_fetchable(tmp_path):
    config = _config(tmp_path)
    lib = SkillLibrary(config)

    ok = lib.add_skill(
        "greet", "say hello to a name",
        "def greet(name):\n    return f'hi {name}'", tags="util greeting",
    )
    assert ok is True

    got = lib.get("greet")
    assert got is not None
    assert got["description"] == "say hello to a name"
    assert "def greet" in got["code"]


def test_add_skill_bad_code_is_rejected_and_not_stored(tmp_path):
    config = _config(tmp_path)
    lib = SkillLibrary(config)

    ok = lib.add_skill("broken", "invalid", "def oops(:\n    pass")
    assert ok is False
    assert lib.get("broken") is None


def test_add_skill_upsert_overwrites(tmp_path):
    config = _config(tmp_path)
    lib = SkillLibrary(config)
    lib.add_skill("s", "v1", "x = 1")
    lib.add_skill("s", "v2", "x = 2")
    assert lib.get("s")["description"] == "v2"
    assert lib.get("s")["code"] == "x = 2"


def test_find_ranks_by_overlap_and_respects_k(tmp_path):
    config = _config(tmp_path)
    lib = SkillLibrary(config)
    lib.add_skill("read_csv", "parse a csv file into rows", "x = 1",
                  tags="csv io")
    lib.add_skill("read_json", "parse a json file", "x = 1", tags="json io")
    lib.add_skill("send_email", "send an email message", "x = 1", tags="smtp")

    results = lib.find("parse csv file", k=2)
    assert results
    assert results[0]["name"] == "read_csv"
    assert len(results) <= 2

    assert lib.find("nonexistent zzz") == []


def test_get_missing_returns_none(tmp_path):
    config = _config(tmp_path)
    assert SkillLibrary(config).get("nope") is None

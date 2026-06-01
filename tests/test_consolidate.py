from __future__ import annotations

from jarvis.config import Config
from jarvis.consolidate import Consolidator


class FakeRouter:
    """Returns a fixed chat reply and records the hard flag used."""

    def __init__(self, content: str) -> None:
        self.content = content
        self.calls = 0
        self.last_hard = None

    def chat(self, messages, tools=None, hard=False):
        self.calls += 1
        self.last_hard = hard
        return {"content": self.content, "tool_calls": [], "model": "fake"}


class FakeMemory:
    """Records add_fact calls and returns a canned recent() history."""

    def __init__(self, recent=None) -> None:
        self._recent = recent if recent is not None else [
            {"role": "user", "content": "I work at a fintech startup"},
            {"role": "assistant", "content": "noted"},
            {"role": "user", "content": "please use dark mode"},
        ]
        self.added = []  # list of (text, kind)

    def recent(self, n: int = 20):
        return self._recent[:n]

    def add_fact(self, text, kind="fact"):
        self.added.append((text, kind))


class FakeUserModel:
    def __init__(self) -> None:
        self.updates = []

    def update(self, data):
        self.updates.append(data)


def _config(tmp_path):
    return Config(cheap_model="fake", strong_model="fake",
                  memory_db=tmp_path / "mem.db")


def test_run_adds_facts_with_consolidated_kind(tmp_path):
    router = FakeRouter('{"facts": ["X works in fintech", "prefers dark mode"]}')
    memory = FakeMemory()
    result = Consolidator(_config(tmp_path), router, memory).run()

    assert result == {"facts_added": 2, "user_updated": False}
    assert router.last_hard is False  # background work -> cheap model
    assert len(memory.added) == 2
    assert all(kind == "consolidated" for _, kind in memory.added)
    assert ("X works in fintech", "consolidated") in memory.added
    assert ("prefers dark mode", "consolidated") in memory.added


def test_run_junk_router_output_adds_nothing_and_does_not_crash(tmp_path):
    router = FakeRouter("sorry, I cannot help with that")
    memory = FakeMemory()
    result = Consolidator(_config(tmp_path), router, memory).run()

    assert result == {"facts_added": 0, "user_updated": False}
    assert memory.added == []


def test_run_applies_user_update_when_usermodel_present(tmp_path):
    router = FakeRouter(
        '{"facts": ["lives in Berlin"], '
        '"user_update": {"location": "Berlin", "role": "engineer"}}'
    )
    memory = FakeMemory()
    usermodel = FakeUserModel()
    result = Consolidator(_config(tmp_path), router, memory, usermodel).run()

    assert result == {"facts_added": 1, "user_updated": True}
    assert usermodel.updates == [{"location": "Berlin", "role": "engineer"}]


def test_run_no_usermodel_means_user_not_updated(tmp_path):
    router = FakeRouter('{"facts": [], "user_update": {"role": "engineer"}}')
    result = Consolidator(_config(tmp_path), router, FakeMemory()).run()
    assert result == {"facts_added": 0, "user_updated": False}


def test_run_empty_user_update_does_not_trigger_update(tmp_path):
    router = FakeRouter('{"facts": ["a"], "user_update": {}}')
    usermodel = FakeUserModel()
    result = Consolidator(
        _config(tmp_path), router, FakeMemory(), usermodel
    ).run()
    assert result["user_updated"] is False
    assert usermodel.updates == []


def test_run_parses_fenced_json(tmp_path):
    router = FakeRouter('```json\n{"facts": ["uses Python daily"]}\n```')
    memory = FakeMemory()
    result = Consolidator(_config(tmp_path), router, memory).run()
    assert result["facts_added"] == 1
    assert memory.added == [("uses Python daily", "consolidated")]


def test_run_skips_blank_and_non_string_facts(tmp_path):
    router = FakeRouter('{"facts": ["good fact", "", "   ", 42, null]}')
    memory = FakeMemory()
    result = Consolidator(_config(tmp_path), router, memory).run()
    assert result["facts_added"] == 1
    assert memory.added == [("good fact", "consolidated")]


def test_run_empty_recent_returns_zeros_without_calling_router(tmp_path):
    router = FakeRouter('{"facts": ["nope"]}')
    memory = FakeMemory(recent=[])
    result = Consolidator(_config(tmp_path), router, memory).run()
    assert result == {"facts_added": 0, "user_updated": False}
    assert router.calls == 0


def test_run_recent_called_with_n_40(tmp_path):
    captured = {}

    class M(FakeMemory):
        def recent(self, n=20):
            captured["n"] = n
            return super().recent(n)

    Consolidator(_config(tmp_path), FakeRouter('{"facts": []}'), M()).run()
    assert captured["n"] == 40


def test_run_never_raises_on_router_exception(tmp_path):
    class Boom:
        def chat(self, messages, tools=None, hard=False):
            raise RuntimeError("router down")

    result = Consolidator(_config(tmp_path), Boom(), FakeMemory()).run()
    assert result == {"facts_added": 0, "user_updated": False}

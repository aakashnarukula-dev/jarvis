from __future__ import annotations

import jarvis.orchestrator as orchestrator_mod
from jarvis.tools.delegate import DelegateTool
from jarvis.types import Risk


class FakeOrchestrator:
    """Stands in for the real Orchestrator: no agents, no LLM."""

    last_init = None
    last_run = None

    def __init__(self, config, router, build_worker):
        FakeOrchestrator.last_init = (config, router, build_worker)

    def run(self, task, max_workers=4):
        FakeOrchestrator.last_run = (task, max_workers)
        return {
            "subtasks": ["alpha", "beta"],
            "results": ["did alpha", "did beta"],
            "merged": "done",
        }


class BoomOrchestrator:
    def __init__(self, config, router, build_worker):
        pass

    def run(self, task, max_workers=4):
        raise RuntimeError("orchestrator exploded")


def test_name_and_schema():
    tool = DelegateTool()
    assert tool.name == "delegate"
    assert tool.input_schema["required"] == ["task"]
    assert "task" in tool.input_schema["properties"]
    assert "max_workers" in tool.input_schema["properties"]


def test_risk_is_ask():
    assert DelegateTool().risk({"task": "x"}) is Risk.ASK


def test_run_returns_merged_summary(monkeypatch):
    # Patch the lazy-imported Orchestrator so run() never builds real agents
    # or calls an LLM.
    FakeOrchestrator.last_init = None
    FakeOrchestrator.last_run = None
    monkeypatch.setattr(orchestrator_mod, "Orchestrator", FakeOrchestrator)

    res = DelegateTool().run({"task": "big task", "max_workers": 7})

    assert res.ok
    assert "done" in res.output
    # Subtasks + results surfaced in the merged summary.
    assert "alpha" in res.output and "did beta" in res.output
    # max_workers forwarded to the orchestrator.
    assert FakeOrchestrator.last_run == ("big task", 7)
    assert res.meta["merged"] == "done"


def test_run_defaults_max_workers(monkeypatch):
    FakeOrchestrator.last_run = None
    monkeypatch.setattr(orchestrator_mod, "Orchestrator", FakeOrchestrator)

    res = DelegateTool().run({"task": "t"})

    assert res.ok
    assert FakeOrchestrator.last_run == ("t", 4)


def test_run_handles_orchestrator_failure(monkeypatch):
    monkeypatch.setattr(orchestrator_mod, "Orchestrator", BoomOrchestrator)

    res = DelegateTool().run({"task": "boom"})

    assert not res.ok
    assert res.error and "orchestrator exploded" in res.error

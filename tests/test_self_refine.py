from __future__ import annotations

from jarvis.agent import Agent
from jarvis.app import default_bus
from jarvis.config import Config
from jarvis.daemon import ProactiveDaemon
from jarvis.memory import Memory
from jarvis.safety import SafetyGate


def test_daemon_auto_schedules_self_refine():
    """consolidate fires after ~1h, curate after ~1d; first run is one interval out."""
    d = ProactiveDaemon(config=Config())
    fired = []
    d._consolidate_job = lambda: fired.append("consolidate")
    d._curate_job = lambda: fired.append("curate")
    d.register_self_refine(consolidate_s=3600, curate_s=86400, now=0.0)

    assert d.tick(100.0) == []                       # nothing due yet
    assert "self:consolidate" in d.tick(4000.0)      # past 1h -> consolidate
    assert "self:curate" in d.tick(90000.0)          # past 1d -> curate
    assert "consolidate" in fired and "curate" in fired


class _FakeSkills:
    def relevant(self, query, k=3):
        return [{"name": "demo_skill", "description": "does a demo"}]


class _FakeUsage:
    def __init__(self):
        self.views = []

    def record_view(self, name, ts):
        self.views.append(name)


class _FR:
    def chat(self, m, tools=None, hard=False):
        return {"content": "x", "tool_calls": [], "model": "f"}


def test_agent_records_skill_usage(tmp_path):
    cfg = Config(memory_db=tmp_path / "m.db", audit_log=tmp_path / "a.jsonl",
                 workspace=tmp_path)
    usage = _FakeUsage()
    agent = Agent(cfg, _FR(), default_bus(cfg), SafetyGate(cfg), Memory(cfg),
                  skills=_FakeSkills(), skill_usage=usage)
    agent._context("run the demo")
    assert usage.views == ["demo_skill"]   # surfacing a skill records a view for the curator

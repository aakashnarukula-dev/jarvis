from __future__ import annotations

from jarvis.agent import Agent
from jarvis.app import default_bus
from jarvis.config import Config
from jarvis.fastpath import MacroCache, tier_for
from jarvis.memory import Memory
from jarvis.safety import SafetyGate


def _config(tmp_path):
    return Config(cheap_model="fake", strong_model="fake",
                  audit_log=tmp_path / "audit.jsonl",
                  memory_db=tmp_path / "mem.db",
                  workspace=tmp_path, auto_approve=True)


class WriteThenDone:
    def __init__(self, target):
        self.target, self.calls = target, 0

    def chat(self, messages, tools=None, hard=False):
        self.calls += 1
        if self.calls == 1:
            return {"content": "", "model": "fake", "tool_calls": [{
                "id": "1", "name": "write_file",
                "args": {"path": self.target, "content": "hi"}}]}
        return {"content": "done", "tool_calls": [], "model": "fake"}


class FakeReflection:
    def __init__(self):
        self.calls = []

    def reflect(self, task, transcript, outcome):
        self.calls.append((task, outcome))
        return {"playbook": "x"}


class FakeSkills:
    def __init__(self):
        self.queried = []

    def relevant(self, query, k=3):
        self.queried.append(query)
        return [{"name": "demo_skill", "description": "does a demo"}]


def test_learning_and_macro_wired(tmp_path):
    config = _config(tmp_path)
    target = str(tmp_path / "out.txt")
    macro = MacroCache(path=str(tmp_path / "macros.json"))
    refl = FakeReflection()
    agent = Agent(config, WriteThenDone(target), default_bus(config),
                  SafetyGate(config), Memory(config),
                  reflection=refl, skills=FakeSkills(), macro=macro, learn=True)

    reply = agent.run("make the out file")

    assert "done" in reply
    assert (tmp_path / "out.txt").read_text() == "hi"
    assert len(refl.calls) == 1                      # reflection fired after a tool turn
    steps = macro.get("make the out file")           # macro recorded the successful run
    assert steps and steps[0]["name"] == "write_file"


def test_skill_and_perception_injected_into_context(tmp_path):
    config = _config(tmp_path)

    class FakePerception:
        def active_app(self): return "Finder"
        def front_window_title(self): return "Downloads"

    agent = Agent(config, WriteThenDone("x"), default_bus(config),
                  SafetyGate(config), Memory(config),
                  skills=FakeSkills(), perception=FakePerception())
    ctx = agent._context("organize my files")
    blob = "\n".join(m["content"] for m in ctx if m["role"] == "system")
    assert "On screen now" in blob and "Finder" in blob
    assert "demo_skill" in blob                       # learned-skill hint injected


def test_fast_path_orders_tools_by_tier(tmp_path):
    config = _config(tmp_path)
    agent = Agent(config, WriteThenDone("x"), default_bus(config),
                  SafetyGate(config), Memory(config))
    tiers = [tier_for(s["function"]["name"]) for s in agent._tool_specs()]
    assert tiers == sorted(tiers)                      # non-decreasing => fastest tiers first


def test_reflect_retry_recovers_from_failure(tmp_path):
    """First attempt loops and fails; the agent self-critiques and the retry
    (with the lesson + strong model) succeeds."""
    config = _config(tmp_path)

    class FailThenSucceed:
        def __init__(self):
            self.calls = 0

        def chat(self, messages, tools=None, hard=False):
            self.calls += 1
            sys_txt = " ".join(m.get("content", "") for m in messages if m["role"] == "system")
            if "diagnose" in sys_txt:                       # the critique call
                return {"content": "It kept repeating; just answer directly.",
                        "tool_calls": [], "model": "f"}
            if "PREVIOUS attempt failed" in sys_txt:        # the retry
                return {"content": "done on retry", "tool_calls": [], "model": "f"}
            # first attempt: repeat one tool to trip the loop guard -> failure
            return {"content": "", "tool_calls": [
                {"id": "1", "name": "list_dir", "args": {"path": str(tmp_path)}}], "model": "f"}

    agent = Agent(config, FailThenSucceed(), default_bus(config),
                  SafetyGate(config), Memory(config), reflection=object())
    reply = agent.run("do the thing")
    assert reply == "done on retry"


def test_fast_path_disabled_keeps_registration_order(tmp_path):
    config = _config(tmp_path)
    agent = Agent(config, WriteThenDone("x"), default_bus(config),
                  SafetyGate(config), Memory(config), fast_path=False)
    names = [s["function"]["name"] for s in agent._tool_specs()]
    assert names[0] == "read_file"                     # original registration order

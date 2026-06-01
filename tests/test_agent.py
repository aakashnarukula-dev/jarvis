from __future__ import annotations

import json

from jarvis.app import default_bus
from jarvis.agent import Agent
from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.safety import SafetyGate


class FakeRouter:
    """Returns a write_file tool call first, then a final answer."""

    def __init__(self, target: str) -> None:
        self.target = target
        self.calls = 0

    def chat(self, messages, tools=None, hard=False):
        self.calls += 1
        if self.calls == 1:
            return {
                "content": "",
                "tool_calls": [{
                    "id": "1", "name": "write_file",
                    "args": {"path": self.target, "content": "hi"},
                }],
                "model": "fake",
            }
        return {"content": "Done — wrote the file.", "tool_calls": [], "model": "fake"}


def _config(tmp_path):
    return Config(
        cheap_model="fake", strong_model="fake",
        audit_log=tmp_path / "audit.jsonl",
        memory_db=tmp_path / "mem.db",
        workspace=tmp_path,
        auto_approve=True,
    )


def test_agent_runs_tool_then_answers(tmp_path):
    target = str(tmp_path / "hello.txt")
    config = _config(tmp_path)
    agent = Agent(config, FakeRouter(target), default_bus(config),
                  SafetyGate(config), Memory(config))

    reply = agent.run("create hello.txt containing hi")

    assert "Done" in reply
    assert (tmp_path / "hello.txt").read_text() == "hi"

    # audit log captured the tool run
    lines = (tmp_path / "audit.jsonl").read_text().strip().splitlines()
    ran = [json.loads(x) for x in lines]
    assert any(r["action"] == "write_file" and r["decision"] == "ran" for r in ran)

    # memory persisted the exchange
    roles = [m["role"] for m in Memory(config).recent(10)]
    assert "user" in roles and "assistant" in roles


def test_agent_blocks_catastrophic_command(tmp_path):
    config = _config(tmp_path)

    class RmRouter:
        def __init__(self): self.calls = 0
        def chat(self, messages, tools=None, hard=False):
            self.calls += 1
            if self.calls == 1:
                return {"content": "", "tool_calls": [{
                    "id": "1", "name": "shell", "args": {"command": "rm -rf /"}}],
                    "model": "fake"}
            return {"content": "ok", "tool_calls": [], "model": "fake"}

    agent = Agent(config, RmRouter(), default_bus(config),
                  SafetyGate(config), Memory(config))
    agent.run("delete everything")

    lines = (tmp_path / "audit.jsonl").read_text().strip().splitlines()
    decisions = [json.loads(x)["decision"] for x in lines]
    assert "deny" in decisions

"""Hermetic tests for the Jarvis MCP *server* (jarvis/mcp_server.py).

These never import the optional ``mcp`` SDK and never touch a real LLM or
``~/.jarvis``: the handler functions are exercised directly with a fake agent,
a fake tool bus and a temp SQLite DB. The one SDK-touching path (``serve``) is
tested by monkeypatching the import to assert a clear, friendly error.
"""
from __future__ import annotations

import builtins
import sqlite3
import time

import pytest

from jarvis import mcp_server
from jarvis.types import Risk, ToolResult


# --------------------------------------------------------------------------- #
# Fakes                                                                        #
# --------------------------------------------------------------------------- #


class _FakeTool:
    def __init__(self, name, *, output="ok", ok=True, error=None,
                 risk=Risk.AUTO, raises=None, schema=None):
        self.name = name
        self.description = f"desc for {name}"
        self.input_schema = schema or {
            "type": "object",
            "properties": {"x": {"type": "string"}},
        }
        self._output = output
        self._ok = ok
        self._error = error
        self._risk = risk
        self._raises = raises
        self.last_args = None

    def risk(self, args):  # noqa: ARG002
        return self._risk

    def run(self, args):
        self.last_args = args
        if self._raises is not None:
            raise self._raises
        return ToolResult(ok=self._ok, output=self._output, error=self._error)


class _FakeBus:
    def __init__(self, tools):
        self._tools = {t.name: t for t in tools}

    def all(self):
        return list(self._tools.values())

    def get(self, name):
        return self._tools.get(name)


class _FakeAgent:
    def __init__(self, reply="agent reply", raises=None):
        self.bus = _FakeBus([_FakeTool("echo")])
        self._reply = reply
        self._raises = raises
        self.tasks = []

    def run(self, task):
        self.tasks.append(task)
        if self._raises is not None:
            raise self._raises
        return self._reply


def _seed_db(path):
    """Create the messages table matching jarvis.memory's schema + seed turns."""
    db = sqlite3.connect(str(path))
    db.executescript(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY, ts REAL, "
        "role TEXT, content TEXT);"
    )
    now = time.time()
    rows = [
        (now - 4, "user", "hello jarvis"),
        (now - 3, "assistant", "hi there"),
        (now - 2, "system", "ignored system row"),
        (now - 1, "user", "what time is it"),
        (now, "assistant", "it is noon"),
    ]
    db.executemany(
        "INSERT INTO messages (ts, role, content) VALUES (?, ?, ?)",
        rows,
    )
    db.commit()
    db.close()


# --------------------------------------------------------------------------- #
# Tool-surface definitions                                                     #
# --------------------------------------------------------------------------- #


def test_tool_definitions_cover_the_four_tools():
    names = {d["name"] for d in mcp_server.tool_definitions()}
    assert names == {
        "jarvis_run",
        "jarvis_tools_list",
        "jarvis_tool_call",
        "conversations_read",
    }
    for d in mcp_server.tool_definitions():
        assert d["description"]
        assert d["inputSchema"]["type"] == "object"


# --------------------------------------------------------------------------- #
# jarvis_tools_list                                                            #
# --------------------------------------------------------------------------- #


def test_tools_list_payload_returns_names_sorted_with_risk_and_schema():
    bus = _FakeBus([
        _FakeTool("zeta", risk=Risk.ASK),
        _FakeTool("alpha", risk=Risk.AUTO),
    ])
    out = mcp_server.tools_list_payload(bus)
    names = [t["name"] for t in out["tools"]]
    assert names == ["alpha", "zeta"]  # sorted
    by_name = {t["name"]: t for t in out["tools"]}
    assert by_name["zeta"]["risk"] == "ask"
    assert by_name["alpha"]["risk"] == "auto"
    assert by_name["alpha"]["input_schema"]["type"] == "object"
    assert by_name["alpha"]["description"] == "desc for alpha"


def test_tools_list_skips_unnamed_and_survives_risk_errors():
    class _BadRisk(_FakeTool):
        def risk(self, args):  # noqa: ARG002
            raise RuntimeError("boom")

    unnamed = _FakeTool("")  # filtered out
    bad = _BadRisk("flaky")
    out = mcp_server.tools_list_payload(_FakeBus([unnamed, bad]))
    names = [t["name"] for t in out["tools"]]
    assert names == ["flaky"]
    assert out["tools"][0]["risk"] == "auto"  # defaulted on error


# --------------------------------------------------------------------------- #
# jarvis_tool_call                                                             #
# --------------------------------------------------------------------------- #


def test_tool_call_dispatches_to_bus_and_returns_output():
    tool = _FakeTool("echo", output="echoed!")
    bus = _FakeBus([tool])
    res = mcp_server.tool_call(bus, "echo", {"x": "hi"})
    assert res == {"ok": True, "output": "echoed!", "error": None}
    assert tool.last_args == {"x": "hi"}


def test_tool_call_unknown_tool_is_error_not_raise():
    res = mcp_server.tool_call(_FakeBus([]), "nope", {})
    assert res["ok"] is False
    assert "unknown tool 'nope'" in res["error"]


def test_tool_call_missing_name_is_error():
    res = mcp_server.tool_call(_FakeBus([_FakeTool("echo")]), "", {})
    assert res["ok"] is False
    assert "missing tool name" in res["error"]


def test_tool_call_none_arguments_become_empty_dict():
    tool = _FakeTool("echo")
    mcp_server.tool_call(_FakeBus([tool]), "echo", None)
    assert tool.last_args == {}


def test_tool_call_wraps_tool_exceptions():
    bus = _FakeBus([_FakeTool("boom", raises=RuntimeError("kaboom"))])
    res = mcp_server.tool_call(bus, "boom", {})
    assert res["ok"] is False
    assert "kaboom" in res["error"]


def test_tool_call_propagates_tool_error_field():
    bus = _FakeBus([_FakeTool("fail", ok=False, output="", error="nope")])
    res = mcp_server.tool_call(bus, "fail", {})
    assert res == {"ok": False, "output": "", "error": "nope"}


# --------------------------------------------------------------------------- #
# conversations_read                                                          #
# --------------------------------------------------------------------------- #


def test_conversations_read_returns_user_and_assistant_oldest_first(tmp_path):
    db = tmp_path / "memory.db"
    _seed_db(db)
    out = mcp_server.conversations_read(db)
    msgs = out["messages"]
    # system row excluded, ordering oldest -> newest
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[0]["content"] == "hello jarvis"
    assert msgs[-1]["content"] == "it is noon"
    assert all("ts" in m for m in msgs)


def test_conversations_read_honors_limit(tmp_path):
    db = tmp_path / "memory.db"
    _seed_db(db)
    out = mcp_server.conversations_read(db, limit=2)
    msgs = out["messages"]
    assert len(msgs) == 2
    # the two NEWEST turns, still oldest -> newest
    assert msgs[0]["content"] == "what time is it"
    assert msgs[1]["content"] == "it is noon"


def test_conversations_read_missing_db_is_empty(tmp_path):
    out = mcp_server.conversations_read(tmp_path / "does-not-exist.db")
    assert out == {"messages": []}


def test_conversations_read_bad_limit_defaults(tmp_path):
    db = tmp_path / "memory.db"
    _seed_db(db)
    out = mcp_server.conversations_read(db, limit="not-an-int")
    assert len(out["messages"]) == 4  # falls back to default, returns all 4


# --------------------------------------------------------------------------- #
# jarvis_run                                                                   #
# --------------------------------------------------------------------------- #


def test_run_task_returns_fake_agent_reply():
    agent = _FakeAgent(reply="done!")
    out = mcp_server.run_task(agent, "do a thing")
    assert out == {"reply": "done!"}
    assert agent.tasks == ["do a thing"]


def test_run_task_empty_task_short_circuits():
    agent = _FakeAgent()
    out = mcp_server.run_task(agent, "   ")
    assert out["reply"] == ""
    assert out["error"] == "empty task"
    assert agent.tasks == []  # agent never invoked


def test_run_task_captures_agent_exception():
    agent = _FakeAgent(raises=RuntimeError("model down"))
    out = mcp_server.run_task(agent, "task")
    assert "model down" in out["reply"]
    assert "model down" in out["error"]


# --------------------------------------------------------------------------- #
# JarvisMCP wiring + dispatch                                                  #
# --------------------------------------------------------------------------- #


def test_jarvismcp_lazy_injection_and_dispatch(tmp_path):
    db = tmp_path / "memory.db"
    _seed_db(db)
    agent = _FakeAgent(reply="lazy reply")
    built = {"count": 0}

    def factory():
        built["count"] += 1
        return agent

    jarvis = mcp_server.JarvisMCP(agent_factory=factory, db_path=db)

    # agent isn't built until first use
    assert built["count"] == 0

    # jarvis_tools_list uses the agent's bus (built lazily here)
    listed = jarvis.dispatch("jarvis_tools_list", {})
    assert built["count"] == 1
    assert [t["name"] for t in listed["tools"]] == ["echo"]

    # jarvis_tool_call hits the agent's fake bus, agent built once -> reused
    called = jarvis.dispatch("jarvis_tool_call", {"name": "echo", "arguments": {"x": "1"}})
    assert called["ok"] is True
    assert built["count"] == 1  # cached, not rebuilt

    # conversations_read uses the injected temp db
    convo = jarvis.dispatch("conversations_read", {"limit": 1})
    assert convo["messages"][0]["content"] == "it is noon"

    # jarvis_run delegates to the fake agent
    ran = jarvis.dispatch("jarvis_run", {"task": "hello"})
    assert ran["reply"] == "lazy reply"


def test_jarvismcp_explicit_bus_overrides_agent_bus():
    explicit = _FakeBus([_FakeTool("only_this")])
    # agent_factory would explode if called; explicit bus must avoid building it.
    def factory():
        raise AssertionError("agent should not be built when bus is injected")

    jarvis = mcp_server.JarvisMCP(agent_factory=factory, bus=explicit, db_path=":memory:")
    out = jarvis.dispatch("jarvis_tools_list", {})
    assert [t["name"] for t in out["tools"]] == ["only_this"]


def test_jarvismcp_dispatch_unknown_tool():
    jarvis = mcp_server.JarvisMCP(bus=_FakeBus([]), db_path=":memory:")
    out = jarvis.dispatch("not_a_tool", {})
    assert out["ok"] is False
    assert "unknown MCP tool" in out["error"]


# --------------------------------------------------------------------------- #
# serve() / SDK-absent behavior                                               #
# --------------------------------------------------------------------------- #


def test_serve_raises_friendly_error_without_mcp(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "mcp" or name.startswith("mcp."):
            raise ImportError("no mcp installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)

    with pytest.raises(mcp_server.MCPNotInstalled) as ei:
        mcp_server.serve(bus=_FakeBus([]), db_path=":memory:")
    # the message must be actionable: mentions the SDK and how to install it
    msg = str(ei.value)
    assert "'mcp'" in msg and "pip install mcp" in msg


def test_build_server_raises_without_mcp(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "mcp" or name.startswith("mcp."):
            raise ImportError("absent")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(mcp_server.MCPNotInstalled):
        mcp_server.build_server(mcp_server.JarvisMCP(bus=_FakeBus([])))


def test_import_sdk_returns_triplet_when_present(monkeypatch):
    """If a future env has the SDK, _import_sdk returns the 3 symbols; if not,
    it raises MCPNotInstalled. Either branch is acceptable and asserted."""
    try:
        triplet = mcp_server._import_sdk()
    except mcp_server.MCPNotInstalled:
        pytest.skip("mcp SDK not installed in this env (expected)")
    else:
        assert len(triplet) == 3

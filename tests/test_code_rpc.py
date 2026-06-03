from __future__ import annotations

import os
import sys
import textwrap

import pytest

from jarvis.tools.base import Tool, ToolBus
from jarvis.tools.code_rpc import (
    CodeRpcTool,
    DEFAULT_WHITELIST,
    bus_dispatcher,
    _scrub_env,
)
from jarvis.types import Risk, ToolResult


def _venv_python() -> str:
    """Prefer the project venv python; fall back to the running interpreter."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cand = os.path.join(here, ".venv", "bin", "python")
    return cand if os.path.exists(cand) else sys.executable


PY = _venv_python()


def make_dispatcher(calls: list, files: dict | None = None):
    """A fake (name, args) -> text tool backend. Records every call."""
    files = files or {}

    def dispatch(name: str, args: dict) -> str:
        calls.append((name, dict(args)))
        if name == "read_file":
            return files.get(args["path"], f"ERROR: no such file {args['path']}")
        if name == "web_search":
            return f"results-for:{args['query']}"
        if name == "shell":
            return f"shell-ran:{args['command']}"
        return f"{name}-ok"

    return dispatch


def test_name_schema_and_risk():
    tool = CodeRpcTool(dispatch=lambda n, a: "x")
    assert tool.name == "run_script"
    assert tool.input_schema["required"] == ["script"]
    assert tool.risk({"script": "print(1)"}) is Risk.ASK


def test_script_reads_file_via_rpc_only_stdout_returns():
    calls: list = []
    files = {"/tmp/secret.txt": "TOPSECRET-CONTENTS"}
    tool = CodeRpcTool(dispatch=make_dispatcher(calls, files), python=PY)

    script = textwrap.dedent(
        """
        import jarvis_tools
        data = jarvis_tools.read_file(path="/tmp/secret.txt")
        # Intermediate result is consumed here; only a derived summary is printed.
        print("LEN", len(data))
        """
    )
    res = tool.run({"script": script})

    assert res.ok, res.error
    # The RPC actually reached the parent dispatcher with the right args.
    assert ("read_file", {"path": "/tmp/secret.txt"}) in calls
    # Only stdout comes back; the raw file contents never appear in the result.
    assert res.output.strip() == "LEN 18"
    assert "TOPSECRET" not in res.output


def test_multiple_tool_calls_aggregate_in_script():
    calls: list = []
    tool = CodeRpcTool(dispatch=make_dispatcher(calls), python=PY)
    script = textwrap.dedent(
        """
        import jarvis_tools
        out = []
        for q in ("a", "b", "c"):
            out.append(jarvis_tools.web_search(query=q))
        # Many intermediate results, but only the count is returned to the LLM.
        print(len(out))
        """
    )
    res = tool.run({"script": script})
    assert res.ok, res.error
    assert res.output.strip() == "3"
    assert [c[0] for c in calls] == ["web_search", "web_search", "web_search"]


def test_positional_call_helper():
    calls: list = []
    tool = CodeRpcTool(dispatch=make_dispatcher(calls), python=PY)
    script = textwrap.dedent(
        """
        import jarvis_tools
        print(jarvis_tools.call("shell", command="echo hi"))
        """
    )
    res = tool.run({"script": script})
    assert res.ok, res.error
    assert res.output.strip() == "shell-ran:echo hi"
    assert calls == [("shell", {"command": "echo hi"})]


def test_script_error_reported_cleanly():
    tool = CodeRpcTool(dispatch=lambda n, a: "x", python=PY)
    script = "raise ValueError('boom in script')"
    res = tool.run({"script": script})
    assert not res.ok
    assert "boom in script" in (res.error or "")
    assert "ValueError" in (res.error or "")


def test_non_whitelisted_tool_rejected():
    calls: list = []
    tool = CodeRpcTool(dispatch=make_dispatcher(calls), python=PY)
    # 'remember' is not in the whitelist; the stub refuses before any RPC.
    script = textwrap.dedent(
        """
        import jarvis_tools
        try:
            jarvis_tools.remember
            print("HAD_ATTR")
        except AttributeError:
            print("NO_ATTR")
        """
    )
    res = tool.run({"script": script})
    assert res.ok, res.error
    assert res.output.strip() == "NO_ATTR"
    assert calls == []  # nothing reached the dispatcher


def test_dispatcher_error_surfaces_in_script():
    def boom(name, args):
        raise RuntimeError("dispatch exploded")

    tool = CodeRpcTool(dispatch=boom, python=PY)
    script = textwrap.dedent(
        """
        import jarvis_tools
        try:
            jarvis_tools.web_search(query="x")
            print("NO_ERROR")
        except RuntimeError as e:
            print("GOT_ERROR", "exploded" in str(e))
        """
    )
    res = tool.run({"script": script})
    assert res.ok, res.error
    assert res.output.strip() == "GOT_ERROR True"


def test_timeout_kills_script():
    tool = CodeRpcTool(dispatch=lambda n, a: "x", python=PY)
    res = tool.run({"script": "import time; time.sleep(30)", "timeout": 1})
    assert not res.ok
    assert "timed out" in (res.error or "")


def test_env_is_scrubbed_of_secrets(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ak-should-not-leak")
    monkeypatch.setenv("SOME_TOKEN", "tok-should-not-leak")
    env = _scrub_env()
    assert "OPENAI_API_KEY" not in env
    assert "ANTHROPIC_API_KEY" not in env
    assert "SOME_TOKEN" not in env
    assert "PATH" in env  # basic env preserved so python can start


def test_subprocess_cannot_see_parent_secrets():
    # End-to-end: a real secret in the parent env must not reach the child.
    os.environ["JARVIS_TEST_SECRET_KEY"] = "leak-me-if-you-can"
    try:
        tool = CodeRpcTool(dispatch=lambda n, a: "x", python=PY)
        script = textwrap.dedent(
            """
            import os
            print(os.environ.get("JARVIS_TEST_SECRET_KEY", "ABSENT"))
            """
        )
        res = tool.run({"script": script})
        assert res.ok, res.error
        assert res.output.strip() == "ABSENT"
    finally:
        os.environ.pop("JARVIS_TEST_SECRET_KEY", None)


def test_no_script_is_error():
    tool = CodeRpcTool(dispatch=lambda n, a: "x", python=PY)
    assert not tool.run({"script": "   "}).ok


def test_unbound_dispatcher_is_error():
    tool = CodeRpcTool()  # no dispatch wired
    res = tool.run({"script": "print(1)"})
    assert not res.ok
    assert "dispatcher" in (res.error or "")


# --- bus_dispatcher + bind_bus wiring --------------------------------------

class _FakeReadFile(Tool):
    name = "read_file"
    description = "read"

    def run(self, args):
        return ToolResult(ok=True, output=f"contents-of:{args['path']}")


def test_bus_dispatcher_routes_to_real_toolbus():
    bus = ToolBus()
    bus.register(_FakeReadFile())
    disp = bus_dispatcher(bus)
    assert disp("read_file", {"path": "/x"}) == "contents-of:/x"
    with pytest.raises(RuntimeError):
        disp("nope", {})


def test_bind_bus_end_to_end():
    bus = ToolBus()
    bus.register(_FakeReadFile())
    tool = CodeRpcTool(python=PY).bind_bus(bus)
    script = textwrap.dedent(
        """
        import jarvis_tools
        print(jarvis_tools.read_file(path="/abc"))
        """
    )
    res = tool.run({"script": script})
    assert res.ok, res.error
    assert res.output.strip() == "contents-of:/abc"


def test_default_whitelist_contents():
    assert "web_search" in DEFAULT_WHITELIST
    assert "read_file" in DEFAULT_WHITELIST
    assert "shell" in DEFAULT_WHITELIST
    # Delegation tools are NOT script-reachable.
    assert "delegate" not in DEFAULT_WHITELIST
    assert "run_script" not in DEFAULT_WHITELIST


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))

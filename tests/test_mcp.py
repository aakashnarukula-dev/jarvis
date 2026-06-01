from __future__ import annotations

import builtins
import json

import pytest

from jarvis import mcp
from jarvis.types import Risk


def test_load_returns_empty_when_config_missing(tmp_path):
    # Point at a path inside an empty tmp dir -> no mcp.json exists.
    missing = tmp_path / "mcp.json"
    assert not missing.exists()
    assert mcp.load_mcp_tools(config_path=missing) == []


def test_load_returns_empty_when_config_home_empty(tmp_path, monkeypatch):
    # No config_path given: falls back to config.HOME, which is empty here.
    monkeypatch.setattr(mcp.config, "HOME", tmp_path)
    assert mcp.load_mcp_tools() == []


def test_load_returns_empty_when_mcp_import_missing(tmp_path, monkeypatch):
    cfg = tmp_path / "mcp.json"
    cfg.write_text(
        json.dumps(
            {"servers": {"fs": {"command": "npx", "args": ["-y", "server-x"]}}}
        )
    )

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "mcp" or name.startswith("mcp."):
            raise ImportError("no mcp installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert mcp.load_mcp_tools(config_path=cfg) == []


def test_load_skips_bad_server_entry(tmp_path):
    cfg = tmp_path / "mcp.json"
    cfg.write_text(json.dumps({"servers": {"broken": {"args": ["x"]}}}))
    # `mcp` SDK is absent in this env, so this also exercises the import guard.
    assert mcp.load_mcp_tools(config_path=cfg) == []


def test_load_invalid_json_is_empty(tmp_path):
    cfg = tmp_path / "mcp.json"
    cfg.write_text("{not json")
    assert mcp.load_mcp_tools(config_path=cfg) == []


class _FakeToolDef:
    name = "echo"
    description = "Echo back the input text."
    inputSchema = {
        "type": "object",
        "properties": {"text": {"type": "string"}},
        "required": ["text"],
    }


def _make_proxy(session_caller=None):
    fake = _FakeToolDef()
    return mcp.MCPToolProxy(
        server="srv",
        tool_name=fake.name,
        description=fake.description,
        input_schema=fake.inputSchema,
        server_spec={"command": "npx", "args": ["-y", "server-x"]},
        session_caller=session_caller,
    )


def test_proxy_name_schema_and_risk():
    proxy = _make_proxy()
    assert proxy.name == "mcp_srv_echo"
    assert proxy.description == "Echo back the input text."
    assert proxy.input_schema == _FakeToolDef.inputSchema
    assert proxy.risk({}) == Risk.ASK
    # spec() should embed the copied schema for the model.
    spec = proxy.spec()
    assert spec["function"]["name"] == "mcp_srv_echo"
    assert spec["function"]["parameters"] == _FakeToolDef.inputSchema


def test_proxy_run_returns_tool_result():
    captured = {}

    def caller(args):
        captured["args"] = args
        return "hello back"

    proxy = _make_proxy(session_caller=caller)
    res = proxy.run({"text": "hello"})
    assert res.ok
    assert res.output == "hello back"
    assert captured["args"] == {"text": "hello"}


def test_proxy_run_wraps_errors():
    def boom(args):
        raise RuntimeError("server exploded")

    proxy = _make_proxy(session_caller=boom)
    res = proxy.run({"text": "x"})
    assert not res.ok
    assert "server exploded" in res.error


class _Block:
    def __init__(self, text):
        self.text = text


class _CallResult:
    def __init__(self, blocks):
        self.content = blocks


def test_result_text_flattens_content_blocks():
    result = _CallResult([_Block("line one"), _Block("line two")])
    assert mcp._result_text(result) == "line one\nline two"


def test_result_text_passthrough_string():
    assert mcp._result_text("raw") == "raw"

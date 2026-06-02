from __future__ import annotations

from types import SimpleNamespace

import pytest

import jarvis.router as router_mod
from jarvis.config import Config
from jarvis.router import ModelRouter, looks_hard


def _resp(content=None, tool_calls=None):
    """Build an OpenAI/LiteLLM-style completion object out of SimpleNamespaces."""
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _tool_call(call_id, name, arguments):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


@pytest.fixture
def config():
    return Config(cheap_model="cheap-x", strong_model="strong-x")


def test_cheap_vs_strong_model_selection(config, monkeypatch):
    seen = {}

    def fake_completion(model, messages, tools, tool_choice):
        seen["model"] = model
        return _resp(content="ok")

    monkeypatch.setattr(router_mod.litellm, "completion", fake_completion)
    r = ModelRouter(config)

    out = r.chat([{"role": "user", "content": "hi"}], hard=False)
    assert seen["model"] == "cheap-x"
    assert out["model"] == "cheap-x"

    out = r.chat([{"role": "user", "content": "hi"}], hard=True)
    assert seen["model"] == "strong-x"
    assert out["model"] == "strong-x"


def test_tool_choice_passed_when_tools_present(config, monkeypatch):
    captured = {}

    def fake_completion(model, messages, tools, tool_choice):
        captured["tool_choice"] = tool_choice
        captured["tools"] = tools
        return _resp(content="ok")

    monkeypatch.setattr(router_mod.litellm, "completion", fake_completion)
    r = ModelRouter(config)

    r.chat([{"role": "user", "content": "hi"}], tools=None)
    assert captured["tool_choice"] is None

    tools = [{"type": "function", "function": {"name": "ls"}}]
    r.chat([{"role": "user", "content": "hi"}], tools=tools)
    assert captured["tool_choice"] == "auto"
    assert captured["tools"] == tools


def test_tool_calls_parsed_with_dict_args(config, monkeypatch):
    tc = _tool_call("call_1", "read_file", '{"path": "/etc/hosts", "n": 5}')

    monkeypatch.setattr(
        router_mod.litellm, "completion",
        lambda **kw: _resp(content=None, tool_calls=[tc]),
    )
    r = ModelRouter(config)
    out = r.chat([{"role": "user", "content": "read it"}])

    assert out["content"] is None
    assert out["tool_calls"] == [
        {"id": "call_1", "name": "read_file", "args": {"path": "/etc/hosts", "n": 5}}
    ]
    assert isinstance(out["tool_calls"][0]["args"], dict)


def test_tool_call_bad_args_default_empty_dict(config, monkeypatch):
    tc = _tool_call("call_2", "broken", "not-json")

    monkeypatch.setattr(
        router_mod.litellm, "completion",
        lambda **kw: _resp(tool_calls=[tc]),
    )
    r = ModelRouter(config)
    out = r.chat([{"role": "user", "content": "go"}])
    assert out["tool_calls"][0]["args"] == {}


def test_plain_content_parsed(config, monkeypatch):
    monkeypatch.setattr(
        router_mod.litellm, "completion",
        lambda **kw: _resp(content="hello world"),
    )
    r = ModelRouter(config)
    out = r.chat([{"role": "user", "content": "hi"}])

    assert out["content"] == "hello world"
    assert out["tool_calls"] == []
    assert out["model"] == "cheap-x"


def test_exception_escalates_then_succeeds(config, monkeypatch):
    calls = []

    def fake_completion(model, messages, tools, tool_choice):
        calls.append(model)
        if model == "cheap-x":
            raise RuntimeError("cheap blew up")
        return _resp(content="recovered")

    monkeypatch.setattr(router_mod.litellm, "completion", fake_completion)
    r = ModelRouter(config)
    out = r.chat([{"role": "user", "content": "hi"}], hard=False)

    assert calls == ["cheap-x", "strong-x"]
    assert out == {"content": "recovered", "tool_calls": [], "model": "strong-x"}


def test_exception_escalates_then_returns_error_dict(config, monkeypatch):
    def fake_completion(model, messages, tools, tool_choice):
        raise RuntimeError(f"boom-{model}")

    monkeypatch.setattr(router_mod.litellm, "completion", fake_completion)
    r = ModelRouter(config)
    out = r.chat([{"role": "user", "content": "hi"}], hard=False)

    assert out["tool_calls"] == []
    assert out["model"] == "strong-x"
    assert "⚠️" in out["content"]  # friendly degraded message, not a raw traceback
    assert "boom-strong-x" in out["content"]


def test_hard_path_failure_does_not_escalate_and_returns_error(config, monkeypatch):
    calls = []

    def fake_completion(model, messages, tools, tool_choice):
        calls.append(model)
        raise RuntimeError("strong down")

    monkeypatch.setattr(router_mod.litellm, "completion", fake_completion)
    r = ModelRouter(config)
    out = r.chat([{"role": "user", "content": "hi"}], hard=True)

    # Started on strong; no second cheap->strong escalation.
    assert calls == ["strong-x"]
    assert out["model"] == "strong-x"
    assert "⚠️" in out["content"]  # friendly degraded message, not a raw traceback


def test_looks_hard_basic_cases():
    assert looks_hard("please refactor this module") is True
    assert looks_hard("why is this failing") is True
    assert looks_hard("Help me architect the system") is True
    assert looks_hard("x" * 801) is True
    assert looks_hard("what time is it") is False
    assert looks_hard("hello") is False

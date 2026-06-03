from __future__ import annotations

from types import SimpleNamespace

import jarvis.router as router_mod
from jarvis.config import Config
from jarvis.cost import CostMeter
from jarvis.dashboard import create_app
from jarvis.router import ModelRouter


def _resp_with_usage(content="ok", prompt=10, completion=5):
    message = SimpleNamespace(content=content, tool_calls=None)
    usage = SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


def test_record_and_total_accumulate(tmp_path):
    m = CostMeter(tmp_path / "cost.json")
    m.record("gpt-x", 10, 5, 0.01)
    m.record("gpt-x", 20, 8, 0.02)

    total = m.total()
    assert total["prompt_tokens"] == 30
    assert total["completion_tokens"] == 13
    assert total["calls"] == 2
    assert abs(total["total_usd"] - 0.03) < 1e-9


def test_by_model_breakdown(tmp_path):
    m = CostMeter(tmp_path / "cost.json")
    m.record("cheap", 10, 2, 0.0)
    m.record("strong", 100, 40, 0.5)
    m.record("cheap", 5, 1, 0.0)

    by = m.total()["by_model"]
    assert set(by) == {"cheap", "strong"}
    assert by["cheap"]["prompt_tokens"] == 15
    assert by["cheap"]["completion_tokens"] == 3
    assert by["cheap"]["calls"] == 2
    assert by["strong"]["usd"] == 0.5
    assert by["strong"]["calls"] == 1


def test_persistence_reload_from_path(tmp_path):
    path = tmp_path / "cost.json"
    CostMeter(path).record("m", 7, 3, 0.05)

    reloaded = CostMeter(path).total()
    assert reloaded["prompt_tokens"] == 7
    assert reloaded["completion_tokens"] == 3
    assert reloaded["calls"] == 1
    assert abs(reloaded["total_usd"] - 0.05) < 1e-9


def test_missing_file_returns_zeros(tmp_path):
    total = CostMeter(tmp_path / "absent.json").total()
    assert total == {
        "total_usd": 0.0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "by_model": {},
        "by_day": {},
        "calls": 0,
    }


def test_corrupt_file_tolerated(tmp_path):
    path = tmp_path / "cost.json"
    path.write_text("{not valid json", encoding="utf-8")

    # Reading a corrupt file must not raise.
    assert CostMeter(path).total()["calls"] == 0
    # And a subsequent record overwrites the garbage cleanly.
    m = CostMeter(path)
    m.record("m", 4, 2, 0.0)
    assert m.total()["prompt_tokens"] == 4


def test_reset_clears_totals(tmp_path):
    path = tmp_path / "cost.json"
    m = CostMeter(path)
    m.record("m", 9, 9, 0.9)
    m.reset()
    assert m.total() == {
        "total_usd": 0.0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "by_model": {},
        "by_day": {},
        "calls": 0,
    }
    assert m.today() == {
        "prompt_tokens": 0, "completion_tokens": 0, "usd": 0.0, "calls": 0}


def test_today_buckets_only_current_day(tmp_path, monkeypatch):
    import jarvis.cost as cost_mod
    path = tmp_path / "cost.json"
    m = CostMeter(path)

    monkeypatch.setattr(cost_mod, "_today_key", lambda: "2026-06-02")
    m.record("m", 100, 40, 0.10)  # yesterday
    monkeypatch.setattr(cost_mod, "_today_key", lambda: "2026-06-03")
    m.record("m", 7, 3, 0.01)     # today

    today = m.today()
    assert today["prompt_tokens"] == 7     # only today's, not the 100 from before
    assert today["completion_tokens"] == 3
    assert today["calls"] == 1
    # the lifetime total still has everything
    assert m.total()["prompt_tokens"] == 107


def test_today_resets_at_day_rollover(tmp_path, monkeypatch):
    import jarvis.cost as cost_mod
    m = CostMeter(tmp_path / "cost.json")
    monkeypatch.setattr(cost_mod, "_today_key", lambda: "2026-06-03")
    m.record("m", 50, 10, 0.0)
    assert m.today()["prompt_tokens"] == 50
    monkeypatch.setattr(cost_mod, "_today_key", lambda: "2026-06-04")  # midnight passed
    assert m.today()["prompt_tokens"] == 0  # new day -> fresh bucket


def test_router_records_usage_and_keeps_keys(tmp_path, monkeypatch):
    cost_file = tmp_path / "cost.json"
    monkeypatch.setenv("JARVIS_COST_FILE", str(cost_file))
    monkeypatch.setattr(router_mod, "_METER", None)

    monkeypatch.setattr(
        router_mod.litellm, "completion",
        lambda **kw: _resp_with_usage(content="hi", prompt=12, completion=4),
    )
    # completion_cost may not understand the fake resp; force a known value.
    monkeypatch.setattr(
        router_mod.litellm, "completion_cost", lambda completion_response: 0.25
    )

    r = ModelRouter(Config(cheap_model="cheap-x", strong_model="strong-x"))
    out = r.chat([{"role": "user", "content": "hi"}])

    assert set(out) >= {"content", "tool_calls", "model"}
    assert out["content"] == "hi"
    assert out["tool_calls"] == []
    assert out["model"] == "cheap-x"

    total = CostMeter(cost_file).total()
    assert total["prompt_tokens"] == 12
    assert total["completion_tokens"] == 4
    assert total["calls"] == 1
    assert abs(total["total_usd"] - 0.25) < 1e-9
    assert total["by_model"]["cheap-x"]["calls"] == 1


def test_router_usage_without_usage_object_is_legacy_shape(tmp_path, monkeypatch):
    cost_file = tmp_path / "cost.json"
    monkeypatch.setenv("JARVIS_COST_FILE", str(cost_file))
    monkeypatch.setattr(router_mod, "_METER", None)

    # resp has no usage attribute at all: result keeps the exact 3-key shape
    # and nothing is recorded.
    bad = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="x", tool_calls=None))]
    )
    monkeypatch.setattr(router_mod.litellm, "completion", lambda **kw: bad)

    r = ModelRouter(Config(cheap_model="cheap-x", strong_model="strong-x"))
    out = r.chat([{"role": "user", "content": "hi"}])

    assert out == {"content": "x", "tool_calls": [], "model": "cheap-x"}
    assert CostMeter(cost_file).total()["calls"] == 0


def test_router_cost_failure_never_raises(tmp_path, monkeypatch):
    cost_file = tmp_path / "cost.json"
    monkeypatch.setenv("JARVIS_COST_FILE", str(cost_file))
    monkeypatch.setattr(router_mod, "_METER", None)

    monkeypatch.setattr(
        router_mod.litellm, "completion",
        lambda **kw: _resp_with_usage(content="x", prompt=3, completion=1),
    )

    def boom(completion_response):
        raise RuntimeError("no pricing")

    monkeypatch.setattr(router_mod.litellm, "completion_cost", boom)

    r = ModelRouter(Config(cheap_model="cheap-x", strong_model="strong-x"))
    out = r.chat([{"role": "user", "content": "hi"}])

    assert out["content"] == "x"
    assert out["usage"]["usd"] == 0.0  # cost lookup failed, defaulted to free
    total = CostMeter(cost_file).total()
    assert total["calls"] == 1
    assert total["prompt_tokens"] == 3
    assert total["total_usd"] == 0.0


def test_dashboard_cost_reads_router_file(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    cost_file = tmp_path / "cost.json"
    monkeypatch.setenv("JARVIS_COST_FILE", str(cost_file))
    CostMeter(cost_file).record("strong-x", 100, 40, 1.5)

    client = TestClient(create_app(Config(audit_log=tmp_path / "audit.jsonl")))
    body = client.get("/api/cost").json()

    assert body["prompt_tokens"] == 100
    assert body["completion_tokens"] == 40
    assert body["total_usd"] == 1.5
    assert body["calls"] == 1
    assert body["by_model"]["strong-x"]["calls"] == 1

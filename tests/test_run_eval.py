from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_eval.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("jarvis_run_eval_cli", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _patch_agent(monkeypatch, mod, score):
    """Stub build_agent/run_eval at their import sites so no real model is hit."""
    monkeypatch.setitem(
        __import__("jarvis.app", fromlist=["build_agent"]).__dict__,
        "build_agent",
        lambda *a, **k: object(),
    )
    fake = {
        "passed": int(score),
        "total": 1,
        "score": score,
        "results": [{"prompt": "p", "expect_tool": "write_file", "called": ["write_file"], "ok": score >= 1.0}],
    }
    monkeypatch.setitem(
        __import__("jarvis.eval", fromlist=["run_eval"]).__dict__,
        "run_eval",
        lambda *a, **k: fake,
    )


def test_exposes_callables():
    mod = _load_module()
    assert callable(mod.main)
    assert callable(mod.run)


def test_parses_args_without_error():
    mod = _load_module()
    ns = mod.parse_args([])
    assert ns.min_score == 0.5
    assert ns.auto is False
    ns = mod.parse_args(["--min-score", "0.8", "--auto"])
    assert ns.min_score == 0.8
    assert ns.auto is True


def test_main_exits_zero_when_score_meets_min(monkeypatch):
    mod = _load_module()
    _patch_agent(monkeypatch, mod, score=1.0)
    monkeypatch.setattr("sys.argv", ["run_eval.py", "--min-score", "0.5"])
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 0


def test_main_exits_one_when_score_below_min(monkeypatch):
    mod = _load_module()
    _patch_agent(monkeypatch, mod, score=0.25)
    monkeypatch.setattr("sys.argv", ["run_eval.py", "--min-score", "0.5"])
    with pytest.raises(SystemExit) as exc:
        mod.main()
    assert exc.value.code == 1


def test_run_returns_int_directly(monkeypatch):
    mod = _load_module()
    _patch_agent(monkeypatch, mod, score=1.0)
    assert mod.run(["--min-score", "0.5"]) == 0
    _patch_agent(monkeypatch, mod, score=0.0)
    assert mod.run(["--min-score", "0.5"]) == 1

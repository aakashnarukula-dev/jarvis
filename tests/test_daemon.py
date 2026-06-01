from __future__ import annotations

import json

from jarvis.config import Config
from jarvis.daemon import ProactiveDaemon


class _RecorderAgent:
    def __init__(self, prompts):
        self._prompts = prompts

    def run(self, prompt: str) -> str:
        self._prompts.append(prompt)
        return f"ran: {prompt}"


class _BoomAgent:
    def run(self, prompt: str) -> str:
        raise RuntimeError("boom")


def _config(tmp_path) -> Config:
    cfg = Config()
    cfg.HOME = tmp_path  # daemon reads config.HOME for its log path
    return cfg


def _write_schedule(tmp_path, jobs) -> str:
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
    return str(path)


def test_load_returns_job_count_and_tick_fires_due_job(tmp_path):
    prompts: list[str] = []
    schedule = _write_schedule(
        tmp_path,
        [
            {"name": "secs", "every_seconds": 10, "prompt": "do A"},
            {"name": "day", "interval": "daily", "prompt": "do B"},
        ],
    )
    daemon = ProactiveDaemon(
        build_agent=lambda: _RecorderAgent(prompts),
        config=_config(tmp_path),
        schedule_path=schedule,
    )

    assert daemon.load() == 2

    fired = daemon.tick(now_ts=0.0)
    assert set(fired) == {"secs", "day"}
    assert set(prompts) == {"do A", "do B"}


def test_daily_alias_resolves_to_86400(tmp_path):
    prompts: list[str] = []
    schedule = _write_schedule(
        tmp_path, [{"name": "day", "interval": "daily", "prompt": "p"}]
    )
    daemon = ProactiveDaemon(
        build_agent=lambda: _RecorderAgent(prompts),
        config=_config(tmp_path),
        schedule_path=schedule,
    )
    daemon.load()

    assert daemon.tick(0.0) == ["day"]      # first run
    assert daemon.tick(86399.0) == []       # still within the day
    assert daemon.tick(86400.0) == ["day"]  # next day boundary


def test_failing_job_is_caught_and_tick_does_not_raise(tmp_path):
    schedule = _write_schedule(
        tmp_path, [{"name": "bad", "every_seconds": 5, "prompt": "explode"}]
    )
    daemon = ProactiveDaemon(
        build_agent=lambda: _BoomAgent(),
        config=_config(tmp_path),
        schedule_path=schedule,
    )
    daemon.load()

    fired = daemon.tick(now_ts=0.0)  # must not raise
    assert fired == ["bad"]

    log = (tmp_path / "proactive.log").read_text(encoding="utf-8")
    assert "bad: ERROR" in log
    assert "boom" in log


def test_successful_run_appended_to_log(tmp_path):
    prompts: list[str] = []
    schedule = _write_schedule(
        tmp_path, [{"name": "ok", "every_seconds": 5, "prompt": "hello"}]
    )
    daemon = ProactiveDaemon(
        build_agent=lambda: _RecorderAgent(prompts),
        config=_config(tmp_path),
        schedule_path=schedule,
    )
    daemon.load()
    daemon.tick(now_ts=0.0)

    log = (tmp_path / "proactive.log").read_text(encoding="utf-8")
    assert "ok: ran: hello" in log

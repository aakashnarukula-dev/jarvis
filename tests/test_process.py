from __future__ import annotations

import time

import pytest

from jarvis.tools.process import (
    ProcessListTool,
    ProcessLogsTool,
    ProcessStartTool,
    ProcessStopTool,
    reset_registry,
)
from jarvis.types import Risk


@pytest.fixture(autouse=True)
def _clean_registry():
    reset_registry()
    yield
    reset_registry()


def _wait(predicate, timeout=5.0, interval=0.02):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


def _find(processes, pid):
    return next(p for p in processes if p["id"] == pid)


def test_start_run_and_capture_output():
    res = ProcessStartTool().run(
        {"command": "python3 -c \"print('hello'); import time; time.sleep(0.05)\""}
    )
    assert res.ok
    pid = res.meta["id"]

    exited = _wait(
        lambda: _find(ProcessListTool().run({}).meta["processes"], pid)["status"]
        == "exited"
    )
    assert exited

    info = _find(ProcessListTool().run({}).meta["processes"], pid)
    assert info["exit_code"] == 0

    logs = ProcessLogsTool().run({"id": pid})
    assert logs.ok
    assert "hello" in logs.output


def test_logs_tail_limits_lines():
    res = ProcessStartTool().run(
        {"command": "python3 -c \"[print(i) for i in range(20)]\""}
    )
    pid = res.meta["id"]
    assert _wait(
        lambda: _find(ProcessListTool().run({}).meta["processes"], pid)["status"]
        == "exited"
    )
    logs = ProcessLogsTool().run({"id": pid, "tail": 3})
    assert logs.ok
    assert logs.output.splitlines() == ["17", "18", "19"]


def test_stop_terminates_running_process():
    res = ProcessStartTool().run({"command": "sleep 5", "name": "sleeper"})
    pid = res.meta["id"]
    assert _find(ProcessListTool().run({}).meta["processes"], pid)["status"] == "running"

    stopped = ProcessStopTool().run({"id": pid})
    assert stopped.ok
    assert _find(ProcessListTool().run({}).meta["processes"], pid)["status"] == "exited"


def test_unknown_id_is_graceful():
    assert not ProcessLogsTool().run({"id": "999"}).ok
    assert not ProcessStopTool().run({"id": "999"}).ok


def test_list_empty():
    res = ProcessListTool().run({})
    assert res.ok
    assert res.meta["processes"] == []


def test_risk_tiers():
    assert ProcessStartTool().risk({}) == Risk.ASK
    assert ProcessStopTool().risk({}) == Risk.ASK
    assert ProcessListTool().risk({}) == Risk.AUTO
    assert ProcessLogsTool().risk({}) == Risk.AUTO

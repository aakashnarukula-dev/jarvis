from __future__ import annotations

import threading
import time

import pytest

from jarvis.tools.base import Tool, ToolBus
from jarvis.tools.delegate import LEAF_DENY, restrict_bus
from jarvis.tools.parallel_delegate import ParallelDelegateTool
from jarvis.types import Risk, ToolResult


class FakeAgent:
    """Records concurrency and echoes the subtask. ``barrier`` proves that N
    children are actually in-flight at the same moment (true parallelism)."""

    def __init__(self, barrier: threading.Barrier | None = None,
                 live: list | None = None, lock: threading.Lock | None = None):
        self._barrier = barrier
        self._live = live
        self._lock = lock

    def run(self, subtask: str) -> str:
        if self._lock is not None and self._live is not None:
            with self._lock:
                self._live.append(subtask)
        if self._barrier is not None:
            # Blocks until all parties arrive -> only releases if truly concurrent.
            self._barrier.wait(timeout=5)
        return f"ran:{subtask}"


def _factory(barrier=None, live=None, lock=None, count=None):
    def make():
        if count is not None:
            count.append(1)
        return FakeAgent(barrier, live, lock)
    return make


def test_name_schema_and_risk():
    tool = ParallelDelegateTool(agent_factory=lambda: FakeAgent())
    assert tool.name == "delegate_parallel"
    assert tool.input_schema["required"] == ["subtasks"]
    assert "subtasks" in tool.input_schema["properties"]
    assert tool.risk({"subtasks": ["a"]}) is Risk.ASK


def test_three_subtasks_run_concurrently_and_collected():
    barrier = threading.Barrier(3)  # all 3 must rendezvous => real concurrency
    live: list[str] = []
    lock = threading.Lock()
    count: list[int] = []
    tool = ParallelDelegateTool(
        agent_factory=_factory(barrier, live, lock, count), max_workers=4
    )

    res = tool.run({"subtasks": ["a", "b", "c"]})

    assert res.ok
    # A fresh agent was built per subtask (isolation).
    assert len(count) == 3
    # All three results collected, in input order.
    assert res.meta["results"] == ["ran:a", "ran:b", "ran:c"]
    assert res.meta["ok_count"] == 3 and res.meta["fail_count"] == 0
    assert sorted(live) == ["a", "b", "c"]
    assert "ran:a" in res.output and "ran:c" in res.output


def test_concurrency_actually_overlaps():
    # Without parallelism the barrier(3) would deadlock and time out; success
    # within the timeout window proves the three ran at once.
    barrier = threading.Barrier(3)
    tool = ParallelDelegateTool(agent_factory=_factory(barrier=barrier),
                                max_workers=3)
    start = time.monotonic()
    res = tool.run({"subtasks": ["x", "y", "z"]})
    assert res.ok
    assert time.monotonic() - start < 5  # did not serialize past the barrier


def test_fail_soft_per_child():
    class FlakyAgent:
        def run(self, subtask: str) -> str:
            if subtask == "boom":
                raise RuntimeError("kaboom")
            return f"ok:{subtask}"

    tool = ParallelDelegateTool(agent_factory=lambda: FlakyAgent())
    res = tool.run({"subtasks": ["good", "boom", "fine"]})

    # Batch still ok overall (>=1 child succeeded); failure reported inline.
    assert res.ok
    assert res.meta["ok_count"] == 2 and res.meta["fail_count"] == 1
    assert res.meta["results"][0] == "ok:good"
    assert "[failed]" in res.meta["results"][1] and "kaboom" in res.meta["results"][1]
    assert res.meta["results"][2] == "ok:fine"


def test_all_children_fail_marks_not_ok():
    class Dead:
        def run(self, subtask: str) -> str:
            raise RuntimeError("nope")

    tool = ParallelDelegateTool(agent_factory=lambda: Dead())
    res = tool.run({"subtasks": ["a", "b"]})
    assert not res.ok
    assert res.meta["ok_count"] == 0


def test_empty_subtasks_is_error():
    tool = ParallelDelegateTool(agent_factory=lambda: FakeAgent())
    res = tool.run({"subtasks": []})
    assert not res.ok and "no subtasks" in (res.error or "")


def test_max_workers_capped():
    # Requesting 100 still caps at the tool's max (here 2).
    count: list[int] = []
    tool = ParallelDelegateTool(agent_factory=_factory(count=count), max_workers=2)
    res = tool.run({"subtasks": ["a", "b", "c", "d"], "max_workers": 100})
    assert res.ok
    assert res.meta["workers"] == 2
    assert len(count) == 4  # all subtasks still run, just 2 at a time


def test_factory_failure_is_isolated():
    calls = {"n": 0}

    def make():
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("cannot build agent")

        class A:
            def run(self, s):
                return f"r:{s}"
        return A()

    tool = ParallelDelegateTool(agent_factory=make)
    res = tool.run({"subtasks": ["a", "b", "c"]})
    assert res.ok  # one bad factory call doesn't sink the batch
    assert res.meta["fail_count"] == 1
    assert any("failed to start sub-agent" in r for r in res.meta["results"])


# --- leaf-can't-recurse guarantees -----------------------------------------

class _Echo(Tool):
    name = "echo"
    description = "echo"

    def run(self, args):
        return ToolResult(ok=True, output="echo")


class _Delegate(Tool):
    name = "delegate"
    description = "delegate"

    def run(self, args):
        return ToolResult(ok=True, output="delegated")


class _ParDelegate(Tool):
    name = "delegate_parallel"
    description = "par"

    def run(self, args):
        return ToolResult(ok=True, output="par")


class _Script(Tool):
    name = "run_script"
    description = "script"

    def run(self, args):
        return ToolResult(ok=True, output="script")


def test_restrict_bus_strips_all_delegation_tools():
    bus = ToolBus()
    for t in (_Echo(), _Delegate(), _ParDelegate(), _Script()):
        bus.register(t)

    leaf = restrict_bus(bus)

    # Leaf keeps ordinary tools but has NO way to delegate / fan-out / run scripts.
    assert leaf.get("echo") is not None
    assert leaf.get("delegate") is None
    assert leaf.get("delegate_parallel") is None
    assert leaf.get("run_script") is None
    assert set(LEAF_DENY) == {"delegate", "delegate_parallel", "run_script"}
    # Parent bus is untouched (shared across children).
    assert bus.get("delegate") is not None


def test_restrict_bus_keep_filter():
    bus = ToolBus()
    for t in (_Echo(), _Delegate()):
        bus.register(t)
    leaf = restrict_bus(bus, keep=frozenset({"echo", "delegate"}))
    assert leaf.get("echo") is not None
    assert leaf.get("delegate") is None  # deny always wins over keep


def test_default_factory_disables_delegate(monkeypatch):
    # Real build path must pass include_delegate=False + auto_approve=True so a
    # leaf agent cannot recurse. We intercept build_agent to assert the kwargs.
    import jarvis.app as app_mod

    seen = {}

    def fake_build_agent(*a, **kw):
        seen.update(kw)

        class A:
            def run(self, s):
                return "x"
        return A()

    monkeypatch.setattr(app_mod, "build_agent", fake_build_agent)
    tool = ParallelDelegateTool()  # no factory -> real default path
    res = tool.run({"subtasks": ["only"]})
    assert res.ok
    assert seen.get("auto_approve") is True
    assert seen.get("include_delegate") is False


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(pytest.main([__file__, "-q"]))

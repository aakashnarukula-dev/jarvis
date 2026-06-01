from __future__ import annotations

import threading
import time

import pytest

from jarvis.config import Config
from jarvis.orchestrator import Orchestrator, _parse_list


class FakeRouter:
    """First .chat call returns a decomposition list; later calls return a merge."""

    def __init__(self, subtasks_content='["alpha", "beta", "gamma"]',
                 merge_content="MERGED"):
        self.subtasks_content = subtasks_content
        self.merge_content = merge_content
        self.calls = []  # captured (messages, hard) per call

    def chat(self, messages, tools=None, hard=False):
        self.calls.append((messages, hard))
        content = self.subtasks_content if len(self.calls) == 1 else self.merge_content
        return {"content": content, "tool_calls": [], "model": "fake"}


class FakeWorker:
    def run(self, text):
        return f"did: {text}"


class SlowWorker:
    """Blocks on a shared barrier to prove subtasks run concurrently."""

    def __init__(self, barrier):
        self.barrier = barrier

    def run(self, text):
        # If workers ran serially this would deadlock / time out at the barrier.
        self.barrier.wait(timeout=5)
        return f"did: {text}"


@pytest.fixture
def config():
    return Config(cheap_model="cheap-x", strong_model="strong-x")


def test_parse_list_json():
    assert _parse_list('["a", "b"]') == ["a", "b"]


def test_parse_list_numbered():
    assert _parse_list("1. first\n2. second\n3) third") == ["first", "second", "third"]


def test_parse_list_empty():
    assert _parse_list("") == []
    assert _parse_list("just prose with no list") == []


def test_decompose_splits_into_multiple(config):
    router = FakeRouter(subtasks_content='["task one", "task two", "task three"]')
    orch = Orchestrator(config, router, build_worker=lambda: FakeWorker())

    subtasks = orch.decompose("do a big thing")
    assert subtasks == ["task one", "task two", "task three"]
    assert len(subtasks) > 1
    # decompose uses the strong model.
    assert router.calls[0][1] is True


def test_decompose_falls_back_to_single_task(config):
    router = FakeRouter(subtasks_content="not parseable as a list")
    orch = Orchestrator(config, router, build_worker=lambda: FakeWorker())
    assert orch.decompose("atomic task") == ["atomic task"]


def test_decompose_single_item_falls_back_to_original(config):
    router = FakeRouter(subtasks_content='["only one"]')
    orch = Orchestrator(config, router, build_worker=lambda: FakeWorker())
    # A single-element decomposition collapses back to the original task.
    assert orch.decompose("original") == ["original"]


def test_run_executes_all_subtasks_and_merges(config):
    router = FakeRouter(
        subtasks_content='["a", "b", "c"]',
        merge_content="FINAL ANSWER",
    )
    built = []

    def build_worker():
        built.append(1)
        return FakeWorker()

    orch = Orchestrator(config, router, build_worker=build_worker)
    out = orch.run("big task", max_workers=4)

    assert out["subtasks"] == ["a", "b", "c"]
    assert out["results"] == ["did: a", "did: b", "did: c"]
    assert out["merged"] == "FINAL ANSWER"
    # One fresh worker per subtask (independent, no shared state).
    assert len(built) == 3
    # Two router calls total: one decompose + one merge.
    assert len(router.calls) == 2


def test_run_merge_fallback_joins_results(config):
    router = FakeRouter(subtasks_content='["a", "b"]', merge_content="")
    orch = Orchestrator(config, router, build_worker=lambda: FakeWorker())
    out = orch.run("task")

    # Empty merge content -> fall back to a joined summary containing each result.
    assert "did: a" in out["merged"]
    assert "did: b" in out["merged"]


class RouteByTextWorker:
    """Raises for the "boom" subtask, otherwise behaves like FakeWorker.

    Workers run concurrently, so per-subtask behavior is keyed off the input
    text rather than build order (which is non-deterministic under threads).
    """

    def run(self, text):
        if "boom" in text:
            raise RuntimeError("worker exploded")
        return f"did: {text}"


def test_run_isolates_worker_failure(config):
    router = FakeRouter(subtasks_content='["ok one", "boom", "ok two"]')
    orch = Orchestrator(config, router, build_worker=lambda: RouteByTextWorker())

    out = orch.run("task")

    assert out["results"][0] == "did: ok one"
    assert out["results"][1].startswith("[failed]")
    assert "worker exploded" in out["results"][1]
    assert out["results"][2] == "did: ok two"


def test_run_executes_subtasks_concurrently(config):
    router = FakeRouter(subtasks_content='["a", "b", "c", "d"]')
    barrier = threading.Barrier(4)  # all four must be in-flight simultaneously
    orch = Orchestrator(config, router, build_worker=lambda: SlowWorker(barrier))

    start = time.monotonic()
    out = orch.run("task", max_workers=4)
    elapsed = time.monotonic() - start

    # The barrier only releases once all 4 workers reach it -> proves parallelism.
    assert out["results"] == ["did: a", "did: b", "did: c", "did: d"]
    assert elapsed < 5

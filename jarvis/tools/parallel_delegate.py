from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from jarvis.tools.base import Tool
from jarvis.tools.delegate import leaf_worker_factory
from jarvis.types import Risk, ToolResult

_MAX_WORKERS_CAP = 4


class ParallelDelegateTool(Tool):
    """Run an explicit list of independent subtasks on isolated leaf subagents,
    concurrently, and collect their summaries (gap A: parallel delegation).

    Unlike :class:`DelegateTool` (which decomposes ONE task via an LLM and
    merges), this tool takes a caller-supplied list of subtasks and fans each
    out to its own fresh ``build_agent``-style Agent with a RESTRICTED toolset
    and ``auto_approve=True``. Leaf agents are built with delegation disabled so
    they cannot recurse / spawn more fan-out. Each child fails soft: one child
    blowing up never sinks the batch.

    The agent factory is injectable (``agent_factory``) so tests can pass a fake
    builder and the orchestrator can wire the real one without import cycles.
    """

    name = "delegate_parallel"
    description = (
        "Run several INDEPENDENT subtasks at once on isolated sub-agents and "
        "collect their results. Pass an explicit list of subtask strings; each "
        "runs concurrently in its own restricted, auto-approving agent. Use for "
        "fan-out work with no ordering or shared state between subtasks."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "subtasks": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Independent subtasks to run in parallel.",
            },
            "max_workers": {
                "type": "integer",
                "description": f"Max concurrent sub-agents (default {_MAX_WORKERS_CAP}).",
            },
        },
        "required": ["subtasks"],
    }

    def __init__(
        self,
        agent_factory: Callable[[], Any] | None = None,
        *,
        max_workers: int = _MAX_WORKERS_CAP,
    ) -> None:
        # ``agent_factory`` builds ONE fresh leaf agent per call. Default builds
        # a real non-recursing, auto-approving agent via jarvis.app.build_agent.
        self._agent_factory = leaf_worker_factory(agent_factory)
        self._cap = max(1, int(max_workers))

    def risk(self, args: dict[str, Any]) -> Risk:
        # Children run tools on the user's behalf -> gate behind approval.
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        raw = args.get("subtasks") or []
        subtasks = [str(s).strip() for s in raw if str(s).strip()]
        if not subtasks:
            return ToolResult(ok=False, error="no subtasks given")

        requested = int(args.get("max_workers") or self._cap)
        workers = max(1, min(self._cap, requested, len(subtasks)))

        results: list[str] = [""] * len(subtasks)
        ok_count = 0
        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = {
                    pool.submit(self._run_one, sub): i
                    for i, sub in enumerate(subtasks)
                }
                for fut in as_completed(futures):
                    i = futures[fut]
                    ok, text = fut.result()  # _run_one never raises
                    results[i] = text
                    if ok:
                        ok_count += 1
        except Exception as e:  # noqa: BLE001 - pool/scheduling failure -> tool error
            return ToolResult(ok=False, error=str(e))

        meta = {
            "subtasks": subtasks,
            "results": results,
            "ok_count": ok_count,
            "fail_count": len(subtasks) - ok_count,
            "workers": workers,
        }
        # Whole batch is "ok" if at least one child succeeded; per-child failures
        # are reported inline so the caller still sees partial progress.
        return ToolResult(ok=ok_count > 0, output=_format(subtasks, results), meta=meta)

    def _run_one(self, subtask: str) -> tuple[bool, str]:
        """Run one subtask on a brand-new isolated leaf agent. Never raises."""
        try:
            agent = self._agent_factory()
        except Exception as e:  # noqa: BLE001 - isolate factory failure per child
            return False, f"[failed to start sub-agent] {e}"
        try:
            out = agent.run(subtask)
            return True, str(out)
        except Exception as e:  # noqa: BLE001 - isolate worker failure per child
            return False, f"[failed] {e}"


def _format(subtasks: list[str], results: list[str]) -> str:
    lines = [f"Ran {len(subtasks)} subtask(s) in parallel:"]
    for i, sub in enumerate(subtasks):
        res = results[i] if i < len(results) else ""
        lines.append(f"  {i + 1}. {sub}\n     -> {res}")
    return "\n".join(lines)

from __future__ import annotations

from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


class DelegateTool(Tool):
    """Fan a large task out to parallel sub-agents via the Orchestrator (gap A5)."""

    name = "delegate"
    description = (
        "Split a large task into independent subtasks and run them in parallel "
        "sub-agents, then merge."
    )
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "task": {
                "type": "string",
                "description": "The large task to decompose and run in parallel.",
            },
            "max_workers": {
                "type": "integer",
                "description": "Max concurrent sub-agents (default 4).",
            },
        },
        "required": ["task"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        # Spawns workers that themselves run tools -> require approval.
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            from jarvis.app import build_agent
            from jarvis.config import Config
            from jarvis.orchestrator import Orchestrator
            from jarvis.router import ModelRouter

            # Workers must not recurse into delegate.
            def build_worker():
                return build_agent(auto_approve=True, include_delegate=False)

            router = ModelRouter(Config())
            orch = Orchestrator(Config(), router, build_worker)
            result = orch.run(args["task"], max_workers=args.get("max_workers", 4))
            return ToolResult(ok=True, output=_format(result), meta=result)
        except Exception as e:  # noqa: BLE001 - surface any failure as a tool error
            return ToolResult(ok=False, error=str(e))


def _format(result: dict[str, Any]) -> str:
    subtasks = result.get("subtasks") or []
    results = result.get("results") or []
    merged = result.get("merged") or ""

    lines = [f"Ran {len(subtasks)} subtask(s) in parallel:"]
    for i, sub in enumerate(subtasks):
        res = results[i] if i < len(results) else ""
        lines.append(f"  {i + 1}. {sub}\n     -> {res}")
    lines.append("")
    lines.append("Merged result:")
    lines.append(merged)
    return "\n".join(lines)

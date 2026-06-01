from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from jarvis.agent import Agent
from jarvis.config import Config
from jarvis.router import ModelRouter

_DECOMPOSE_PROMPT = (
    "Split the user's task into a list of independent subtasks that can each be "
    "done in isolation, with no shared state and no ordering dependency between "
    "them. Keep subtasks coarse (prefer few). Reply ONLY with a JSON array of "
    "strings, e.g. [\"subtask one\", \"subtask two\"]. If the task is already "
    "atomic, return a single-element array."
)

_MERGE_PROMPT = (
    "You are merging the results of independently-executed subtasks into one "
    "coherent final answer for the original task. Use only the provided summaries. "
    "Be concise and do not invent work that was not reported."
)


def _parse_list(content: str) -> list[str]:
    """Extract subtasks from a JSON array or a numbered/bulleted list."""
    if not content:
        return []

    match = re.search(r"\[.*\]", content, re.DOTALL)
    if match:
        try:
            data = json.loads(match.group(0))
            items = [str(x).strip() for x in data if str(x).strip()]
            if items:
                return items
        except (TypeError, ValueError):
            pass

    items = []
    for line in content.splitlines():
        stripped = re.sub(r"^\s*(?:[-*]|\d+[.)])\s+", "", line).strip()
        if stripped and stripped != line.strip():
            items.append(stripped)
    return items


class Orchestrator:
    """Hub-and-spoke parallel orchestrator (Spec 4).

    Decomposes a task into independent subtasks, runs each on its own fresh
    worker agent concurrently, collects per-worker summaries (not transcripts),
    and synthesizes a merged final answer.
    """

    def __init__(
        self,
        config: Config,
        router: ModelRouter,
        build_worker: Callable[[], Agent],
    ) -> None:
        self.config = config
        self.router = router
        self.build_worker = build_worker

    def decompose(self, task: str) -> list[str]:
        messages = [
            {"role": "system", "content": _DECOMPOSE_PROMPT},
            {"role": "user", "content": task},
        ]
        resp = self.router.chat(messages, hard=True)
        subtasks = _parse_list(resp.get("content") or "")
        if len(subtasks) <= 1:
            return [task]
        return subtasks

    def run(self, task: str, max_workers: int = 4) -> dict:
        subtasks = self.decompose(task)

        results = [""] * len(subtasks)
        with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
            futures = {
                pool.submit(self._run_one, sub): i
                for i, sub in enumerate(subtasks)
            }
            for fut, i in futures.items():
                results[i] = fut.result()

        merged = self._merge(task, subtasks, results)
        return {"subtasks": subtasks, "results": results, "merged": merged}

    def _run_one(self, subtask: str) -> str:
        """Run one subtask on its own fresh worker; never raise."""
        try:
            return self.build_worker().run(subtask)
        except Exception as e:  # noqa: BLE001 - isolate worker failure
            return f"[failed] {e}"

    def _merge(self, task: str, subtasks: list[str], results: list[str]) -> str:
        joined = "\n\n".join(
            f"Subtask {i + 1}: {sub}\nResult: {res}"
            for i, (sub, res) in enumerate(zip(subtasks, results))
        )
        messages = [
            {"role": "system", "content": _MERGE_PROMPT},
            {"role": "user", "content": f"Original task: {task}\n\n{joined}"},
        ]
        resp = self.router.chat(messages, hard=True)
        content = (resp.get("content") or "").strip()
        return content or joined

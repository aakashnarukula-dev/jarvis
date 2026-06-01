from __future__ import annotations

import json
from typing import Any

import litellm

from jarvis.config import Config

_HARD_KEYWORDS = (
    "debug", "architect", "plan", "refactor", "design", "complex", "why",
)


def looks_hard(text: str) -> bool:
    """Heuristic: is this prompt worth the strong model?

    True for long inputs or anything mentioning reasoning-heavy keywords.
    """
    if len(text) > 800:
        return True
    lowered = text.lower()
    return any(kw in lowered for kw in _HARD_KEYWORDS)


def _normalize(resp: Any, model: str) -> dict[str, Any]:
    """Turn an OpenAI/LiteLLM completion object into our flat dict shape."""
    message = resp.choices[0].message
    content = getattr(message, "content", None)

    tool_calls: list[dict[str, Any]] = []
    for tc in getattr(message, "tool_calls", None) or []:
        try:
            args = json.loads(tc.function.arguments)
        except (TypeError, ValueError):
            args = {}
        tool_calls.append({"id": tc.id, "name": tc.function.name, "args": args})

    return {"content": content, "tool_calls": tool_calls, "model": model}


class ModelRouter:
    """Routes chat completions through LiteLLM, picking cheap vs strong model.

    Falls back from the cheap model to the strong model once on error, and
    never raises out of ``chat`` so the agent loop can keep running.
    """

    def __init__(self, config: Config) -> None:
        self.config = config

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        hard: bool = False,
    ) -> dict:
        model = self.config.strong_model if hard else self.config.cheap_model
        try:
            return self._complete(model, messages, tools)
        except Exception as e:  # noqa: BLE001 - escalate, then degrade gracefully
            if model == self.config.cheap_model:
                strong = self.config.strong_model
                try:
                    return self._complete(strong, messages, tools)
                except Exception as e2:  # noqa: BLE001
                    return {"content": f"[router error] {e2}",
                            "tool_calls": [], "model": strong}
            return {"content": f"[router error] {e}",
                    "tool_calls": [], "model": model}

    def _complete(
        self, model: str, messages: list[dict], tools: list[dict] | None
    ) -> dict:
        resp = litellm.completion(
            model=model,
            messages=messages,
            tools=tools,
            tool_choice="auto" if tools else None,
        )
        return _normalize(resp, model)

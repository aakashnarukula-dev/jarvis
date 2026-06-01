from __future__ import annotations

import json
import os
from typing import Any

import litellm

from jarvis.config import Config
from jarvis.cost import CostMeter

_HARD_KEYWORDS = (
    "debug", "architect", "plan", "refactor", "design", "complex", "why",
)


def _cost_meter() -> CostMeter:
    """Module-level singleton; honors JARVIS_COST_FILE for tests/overrides."""
    path = os.environ.get("JARVIS_COST_FILE") or None
    global _METER
    if _METER is None or str(_METER.path) != str(CostMeter(path).path):
        _METER = CostMeter(path)
    return _METER


_METER: CostMeter | None = None


def _track_usage(resp: Any, model: str) -> dict[str, Any] | None:
    """Best-effort token/cost capture; never raises into the chat path.

    Returns a usage dict when the response carried a usage object, else
    ``None`` so callers can keep the legacy 3-key result shape untouched.
    """
    try:
        u = getattr(resp, "usage", None)
        if u is None:
            return None
        usage = {
            "prompt_tokens": int(getattr(u, "prompt_tokens", 0) or 0),
            "completion_tokens": int(getattr(u, "completion_tokens", 0) or 0),
            "usd": 0.0,
        }
        try:
            usage["usd"] = float(
                litellm.completion_cost(completion_response=resp) or 0.0
            )
        except Exception:  # noqa: BLE001 - local models are free; cost is optional
            usage["usd"] = 0.0
        _cost_meter().record(
            model,
            usage["prompt_tokens"],
            usage["completion_tokens"],
            usage["usd"],
        )
        return usage
    except Exception:  # noqa: BLE001 - usage tracking must never break chat
        return None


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

    from jarvis.json_repair import safe_args

    tool_calls: list[dict[str, Any]] = []
    for tc in getattr(message, "tool_calls", None) or []:
        # safe_args repairs malformed JSON that small/local models sometimes emit
        tool_calls.append({"id": tc.id, "name": tc.function.name,
                           "args": safe_args(tc.function.arguments)})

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
        out = _normalize(resp, model)
        usage = _track_usage(resp, model)
        if usage is not None:
            out["usage"] = usage
        return out

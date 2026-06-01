from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from jarvis.config import HOME

_DEFAULT_PATH = HOME / "cost.json"

_EMPTY: dict[str, Any] = {
    "total_usd": 0.0,
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "by_model": {},
    "calls": 0,
}


class CostMeter:
    """Persistent token/cost accumulator backed by a JSON file.

    Tolerates a missing or corrupt file by starting from zero, and writes
    atomically so concurrent agent turns never see a half-written file.
    """

    def __init__(self, path: str | os.PathLike | None = None) -> None:
        self.path = Path(path) if path is not None else _DEFAULT_PATH

    def _load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return dict(_EMPTY, by_model={})
        if not isinstance(raw, dict):
            return dict(_EMPTY, by_model={})
        data = dict(_EMPTY, by_model={})
        data["total_usd"] = float(raw.get("total_usd", 0.0) or 0.0)
        data["prompt_tokens"] = int(raw.get("prompt_tokens", 0) or 0)
        data["completion_tokens"] = int(raw.get("completion_tokens", 0) or 0)
        data["calls"] = int(raw.get("calls", 0) or 0)
        by_model = raw.get("by_model")
        if isinstance(by_model, dict):
            for name, entry in by_model.items():
                if isinstance(entry, dict):
                    data["by_model"][str(name)] = {
                        "prompt_tokens": int(entry.get("prompt_tokens", 0) or 0),
                        "completion_tokens": int(
                            entry.get("completion_tokens", 0) or 0
                        ),
                        "usd": float(entry.get("usd", 0.0) or 0.0),
                        "calls": int(entry.get("calls", 0) or 0),
                    }
        return data

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def record(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        usd: float = 0.0,
    ) -> None:
        data = self._load()
        prompt_tokens = int(prompt_tokens or 0)
        completion_tokens = int(completion_tokens or 0)
        usd = float(usd or 0.0)

        data["total_usd"] += usd
        data["prompt_tokens"] += prompt_tokens
        data["completion_tokens"] += completion_tokens
        data["calls"] += 1

        entry = data["by_model"].setdefault(
            model,
            {"prompt_tokens": 0, "completion_tokens": 0, "usd": 0.0, "calls": 0},
        )
        entry["prompt_tokens"] += prompt_tokens
        entry["completion_tokens"] += completion_tokens
        entry["usd"] += usd
        entry["calls"] += 1

        self._write(data)

    def total(self) -> dict[str, Any]:
        return self._load()

    def reset(self) -> None:
        self._write(dict(_EMPTY, by_model={}))

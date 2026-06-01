from __future__ import annotations

import json
from pathlib import Path

from jarvis import config as _config_module

_DAY = 86400.0


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, ValueError, OSError):
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True))


class SkillUsage:
    """Hermes-style usage telemetry for skills, persisted as JSON.

    Tracks per-skill use/view/patch counters plus a last-used timestamp so the
    Curator can age skills by real activity rather than wall-clock alone.
    """

    def __init__(self, path: Path | None = None) -> None:
        self._path = Path(path) if path else _config_module.HOME / "skills_usage.json"

    def _load(self) -> dict:
        data = _read_json(self._path, {})
        return data if isinstance(data, dict) else {}

    def _entry(self, store: dict, name: str) -> dict:
        entry = store.get(name)
        if not isinstance(entry, dict):
            entry = {}
        return {
            "use_count": int(entry.get("use_count", 0)),
            "view_count": int(entry.get("view_count", 0)),
            "patch_count": int(entry.get("patch_count", 0)),
            "last_used_ts": float(entry.get("last_used_ts", 0.0)),
        }

    def _bump(self, name: str, field: str, ts: float | None) -> None:
        store = self._load()
        entry = self._entry(store, name)
        entry[field] += 1
        if ts is not None:
            entry["last_used_ts"] = float(ts)
        store[name] = entry
        _write_json(self._path, store)

    def record_use(self, name: str, ts: float | None = None) -> None:
        self._bump(name, "use_count", ts)

    def record_view(self, name: str, ts: float | None = None) -> None:
        self._bump(name, "view_count", ts)

    def record_patch(self, name: str, ts: float | None = None) -> None:
        self._bump(name, "patch_count", ts)

    def get(self, name: str) -> dict:
        return self._entry(self._load(), name)

    def all(self) -> dict:
        store = self._load()
        return {name: self._entry(store, name) for name in store}


class Curator:
    """Skill-library hygiene loop: usage-weighted aging that never deletes.

    Classifies tracked skills as active/stale/archive by idle time and moves
    archive-classified names into a recoverable archive list. The usage store is
    backed up before any mutation and entries are never removed.
    """

    def __init__(self, config, usage: SkillUsage, archive_path: Path | None = None) -> None:
        self.config = config
        self.usage = usage
        self.archive_path = (
            Path(archive_path) if archive_path
            else _config_module.HOME / "skills_archive.json"
        )

    @property
    def _backup_path(self) -> Path:
        return self.usage._path.with_suffix(self.usage._path.suffix + ".bak")

    def _load_archive(self) -> list[str]:
        data = _read_json(self.archive_path, [])
        return [str(n) for n in data] if isinstance(data, list) else []

    def run(self, now_ts: float, stale_days: int = 30, archive_days: int = 90) -> dict:
        store = self.usage.all()
        _write_json(self._backup_path, store)  # backup before mutating

        report = {"active": [], "stale": [], "archived": []}
        for name, entry in store.items():
            idle_days = (now_ts - entry["last_used_ts"]) / _DAY
            if idle_days < stale_days:
                report["active"].append(name)
            elif idle_days < archive_days:
                report["stale"].append(name)
            else:
                report["archived"].append(name)

        if report["archived"]:
            archived = sorted(set(self._load_archive()) | set(report["archived"]))
            _write_json(self.archive_path, archived)

        for key in report:
            report[key].sort()
        return report

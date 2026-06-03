"""Skill-library garbage collection / hygiene (Hermes `curator` analogue).

The existing :class:`jarvis.curator.Curator` ages the *usage telemetry* store.
This module's :class:`Curator` operates on the *actual skill library*
(``SkillManager``): it transitions stale, agent-created skills toward an
archived state, consolidates obvious duplicates, and **never deletes** —
everything is archive-only and restorable from a JSON manifest that snapshots
the skill's code at archive time.

Design constraints honored here:
  - NEVER delete. Archiving = recording the skill (name + code snapshot) in a
    restorable manifest and marking it archived. The source library is left
    intact (there is no destructive API, and we don't add one).
  - Only touch skills CREATED BY THE AGENT. Bundled / protected names are never
    archived. The protected set is supplied by the caller (e.g. the names that
    ship in the default skill pack) plus any names matched by ``protect``.
  - Usage-weighted aging: a skill is stale only if it has had NO recorded use in
    the last ``stale_days`` (via the shared :class:`SkillUsage` telemetry).
  - No-op safe: callable on a schedule with zero skills / missing files; returns
    a structured report and raises nothing.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from jarvis import config as _config_module

_DAY = 86400.0
_WORD = re.compile(r"[a-z0-9]+")


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, ValueError, OSError):
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True))


def _norm_code(code: str) -> str:
    """Normalize skill code for cheap duplicate detection (whitespace-insensitive)."""
    return "\n".join(line.rstrip() for line in (code or "").splitlines() if line.strip())


def _tokens(text: str) -> set[str]:
    return set(_WORD.findall((text or "").lower()))


class Curator:
    """Archive stale agent-created skills and fold obvious duplicates. No deletes.

    Args:
        skills: a ``SkillManager``-like object exposing ``.all() -> [{name,
            description, code}]``. (Read-only here — we never mutate it.)
        usage: a ``jarvis.curator.SkillUsage`` instance (shared telemetry).
        protected: iterable of skill names that are bundled/built-in and must
            never be archived.
        protect: optional iterable of regex strings; any skill name matching one
            is also protected (e.g. a naming convention for bundled packs).
        archive_path: JSON manifest of archived skills (restorable snapshots).
    """

    def __init__(
        self,
        skills,
        usage,
        *,
        protected=None,
        protect=None,
        archive_path: Path | None = None,
    ) -> None:
        self.skills = skills
        self.usage = usage
        self.protected = set(protected or ())
        self._protect_res = [re.compile(p) for p in (protect or ())]
        self.archive_path = (
            Path(archive_path) if archive_path
            else _config_module.HOME / "skills_gc_archive.json"
        )

    # -- protection ---------------------------------------------------------

    def _is_protected(self, name: str) -> bool:
        if name in self.protected:
            return True
        return any(rx.search(name) for rx in self._protect_res)

    # -- archive store ------------------------------------------------------

    def _load_archive(self) -> dict:
        data = _read_json(self.archive_path, {})
        return data if isinstance(data, dict) else {}

    def is_archived(self, name: str) -> bool:
        return name in self._load_archive()

    def _archive(self, archive: dict, skill: dict, now_ts: float, reason: str) -> None:
        name = skill.get("name")
        if not name or self._is_protected(name):
            return
        if name in archive:
            return  # idempotent — already archived, keep the original snapshot
        archive[name] = {
            "name": name,
            "description": skill.get("description", ""),
            "code": skill.get("code", ""),  # snapshot so the skill is restorable
            "archived_ts": now_ts,
            "reason": reason,
        }

    def restore(self, name: str) -> dict | None:
        """Pull an archived skill snapshot back out (for an orchestrator to re-save)."""
        archive = self._load_archive()
        entry = archive.pop(name, None)
        if entry is None:
            return None
        _write_json(self.archive_path, archive)
        return entry

    # -- main loop ----------------------------------------------------------

    def run(
        self,
        now_ts: float | None = None,
        stale_days: int = 30,
        *,
        consolidate: bool = True,
    ) -> dict:
        """Classify + archive stale skills and fold duplicates. No-op safe."""
        now_ts = time.time() if now_ts is None else now_ts
        report = {
            "active": [],
            "archived": [],
            "consolidated": [],
            "protected": [],
            "skipped": False,
        }
        try:
            all_skills = list(self.skills.all() or [])
        except Exception:  # noqa: BLE001 - never raise on a schedule
            report["skipped"] = True
            return report

        if not all_skills:
            return report

        archive = self._load_archive()
        before = len(archive)
        usage_all = self._usage_all()

        # 1) Consolidate obvious duplicates (identical normalized code).
        #    Keep the most-recently-used member; archive the rest as duplicates.
        if consolidate:
            self._consolidate(all_skills, archive, usage_all, now_ts, report)

        # 2) Age the remaining agent-created skills by recorded use.
        for skill in all_skills:
            name = skill.get("name")
            if not name or name in archive:
                continue
            if self._is_protected(name):
                report["protected"].append(name)
                continue
            entry = usage_all.get(name, {})
            last = float(entry.get("last_used_ts", 0.0) or 0.0)
            # Unknown skills (no telemetry at all) are treated as never-used:
            # their idle clock starts from epoch, so they age out like any stale
            # skill rather than living forever untracked.
            idle_days = (now_ts - last) / _DAY
            if idle_days >= stale_days:
                self._archive(archive, skill, now_ts, reason="stale")
                report["archived"].append(name)
            else:
                report["active"].append(name)

        if len(archive) != before:
            _write_json(self.archive_path, archive)

        for key in ("active", "archived", "consolidated", "protected"):
            report[key] = sorted(set(report[key]))
        return report

    # -- helpers ------------------------------------------------------------

    def _usage_all(self) -> dict:
        try:
            return dict(self.usage.all() or {})
        except Exception:  # noqa: BLE001
            return {}

    def _consolidate(
        self, all_skills, archive, usage_all, now_ts, report
    ) -> None:
        groups: dict[str, list[dict]] = {}
        for skill in all_skills:
            name = skill.get("name")
            if not name or name in archive or self._is_protected(name):
                continue
            groups.setdefault(_norm_code(skill.get("code", "")), []).append(skill)

        for code_key, members in groups.items():
            if not code_key or len(members) < 2:
                continue
            # Keep the most-recently-used (then lexically-first) skill; archive others.
            def _rank(s: dict):
                u = usage_all.get(s.get("name"), {})
                return (float(u.get("last_used_ts", 0.0) or 0.0), s.get("name") or "")
            members_sorted = sorted(members, key=_rank, reverse=True)
            for dup in members_sorted[1:]:
                self._archive(archive, dup, now_ts, reason="duplicate")
                report["consolidated"].append(dup.get("name"))


def run(skills, usage, **kwargs) -> dict:
    """Module-level convenience: build a Curator and run it once (schedule-friendly)."""
    return Curator(skills, usage, **{
        k: kwargs.pop(k) for k in ("protected", "protect", "archive_path")
        if k in kwargs
    }).run(**kwargs)

"""Portable skill-pack loader (agentskills.io / SKILL.md style).

A skill pack is a directory ``<name>/SKILL.md`` under ``~/.jarvis/skills``.
Each ``SKILL.md`` is YAML-ish frontmatter delimited by ``---`` lines holding
``name`` / ``description`` keys, followed by a markdown body of instructions
the agent should follow when the skill is invoked.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis.config import HOME
from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

SKILLS_DIR = HOME / "skills"


def _skills_dir(directory: str | Path | None) -> Path:
    return Path(directory) if directory is not None else SKILLS_DIR


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Split a SKILL.md into (frontmatter dict, body).

    Frontmatter is a leading ``---`` fenced block of ``key: value`` lines. No
    yaml dependency: a simple line parser splitting on the first colon.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    meta: dict[str, str] = {}
    body_start = len(lines)
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            body_start = i + 1
            break
        line = lines[i]
        if not line.strip() or ":" not in line:
            continue
        key, _, value = line.partition(":")
        meta[key.strip().lower()] = value.strip()
    else:
        # No closing fence -> treat as malformed (no real frontmatter).
        return {}, text
    body = "\n".join(lines[body_start:]).strip()
    return meta, body


def load_skillpacks(directory: str | Path | None = None) -> list[dict[str, str]]:
    """Scan ``directory`` for ``<name>/SKILL.md`` packs and parse them.

    Returns a list of ``{"name", "description", "path", "body"}`` dicts.
    A missing directory yields ``[]``; malformed packs are skipped.
    """
    base = _skills_dir(directory)
    if not base.is_dir():
        return []
    packs: list[dict[str, str]] = []
    for entry in sorted(base.iterdir()):
        skill_file = entry / "SKILL.md"
        if not skill_file.is_file():
            continue
        try:
            text = skill_file.read_text(encoding="utf-8")
            meta, body = _parse_frontmatter(text)
            name = meta.get("name") or entry.name
            if not meta:  # no parseable frontmatter -> malformed, skip
                continue
            packs.append(
                {
                    "name": name,
                    "description": meta.get("description", ""),
                    "path": str(skill_file),
                    "body": body,
                }
            )
        except Exception:
            continue
    return packs


def skillpack_summaries(directory: str | Path | None = None) -> str:
    """A short ``name: description`` list for injecting into context."""
    return "\n".join(
        f"{p['name']}: {p['description']}".rstrip(": ").rstrip()
        for p in load_skillpacks(directory)
    )


class UseSkillTool(Tool):
    name = "use_skill"
    description = (
        "Load a portable skill pack by name and return its instructions "
        "(the SKILL.md body) for you to follow."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Name of the skill pack to use."},
        },
        "required": ["name"],
    }

    def __init__(self, directory: str | Path | None = None) -> None:
        self.directory = directory

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        name = args["name"]
        for pack in load_skillpacks(self.directory):
            if pack["name"] == name:
                return ToolResult(ok=True, output=pack["body"], meta={"path": pack["path"]})
        return ToolResult(ok=False, error=f"no skill pack named {name!r}")

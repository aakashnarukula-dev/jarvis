from __future__ import annotations

import datetime
import json
import re
from typing import Any, Callable

from jarvis.config import Config
from jarvis.tools.base import Tool
from jarvis.types import Risk

# Catastrophic patterns, matched case-insensitively against every string arg
# value. Each (label, regex source); the label is surfaced in the deny reason.
# The `[a-z]` class spans both cases because every pattern is IGNORECASE.
_CATASTROPHIC_SRC: list[tuple[str, str]] = [
    # Recursive-force delete in either flag order (-rf/-fr). Root target is
    # anchored to the bare filesystem root, so scoped deletes such as
    # `rm -rf /tmp/x` are NOT treated as catastrophic.
    ("rm -rf /", r"\brm\s+-[a-z]*(?:rf|fr)[a-z]*\s+/(?:\s|$)"),
    ("rm -rf ~", r"\brm\s+-[a-z]*(?:rf|fr)[a-z]*\s+~"),
    ("rm -rf *", r"\brm\s+-[a-z]*(?:rf|fr)[a-z]*\s+\*"),
    ("sudo rm", r"\bsudo\s+rm\b"),
    ("mkfs", r"\bmkfs\b"),
    ("dd if=", r"\bdd\s+if="),
    (":(){", r":\(\)\s*\{"),  # fork bomb
    ("DROP TABLE", r"\bdrop\s+table\b"),
    ("DROP DATABASE", r"\bdrop\s+database\b"),
    ("TRUNCATE TABLE", r"\btruncate\s+table\b"),
    ("shutdown", r"\bshutdown\b"),
    ("reboot", r"\breboot\b"),
    ("> /dev/sd", r">\s*/dev/sd"),
    ("chmod -R 777 /", r"\bchmod\s+-[a-z]*r[a-z]*\s+777\s+/(?:\s|$)"),
    ("git push --force to main",
     r"\bgit\s+push\b.*(?:--force|-f)\b.*\b(?:main|master)\b"),
]

_CATASTROPHIC: list[tuple[str, re.Pattern[str]]] = [
    (label, re.compile(src, re.IGNORECASE)) for label, src in _CATASTROPHIC_SRC
]

# Tools whose effects can reach outside the workspace / be irreversible.
_SENSITIVE_TOOLS = {"shell", "run_python", "write_file", "edit_file"}

# Substrings that suggest an outward/irreversible target.
_OUTWARD_HINTS = ("/", "~", "..", "curl", "wget", "ssh", "scp", "http://",
                  "https://", "push", "deploy", "delete", "remove")


def _strings(args: dict[str, Any]) -> list[str]:
    return [v for v in args.values() if isinstance(v, str)]


class SafetyGate:
    def __init__(self, config: Config) -> None:
        self.config = config

    def pre_filter(self, name: str, args: dict) -> str | None:
        """Deterministic DENY. Return a reason if any string arg value matches a
        catastrophic pattern, else None."""
        for value in _strings(args):
            for label, pattern in _CATASTROPHIC:
                if pattern.search(value):
                    return f"blocked: matches catastrophic pattern '{label}'"
        return None

    def assess(self, tool: Tool | None, name: str, args: dict) -> Risk:
        """Start from the tool's own risk (AUTO if no tool), then escalate to ASK
        for sensitive tools whose command/path looks outward or irreversible."""
        if self.pre_filter(name, args):
            return Risk.DENY
        risk = tool.risk(args) if tool else Risk.AUTO
        if risk is Risk.DENY or risk is Risk.ASK:
            return risk
        if name in _SENSITIVE_TOOLS and self._looks_outward(args):
            return Risk.ASK
        return risk

    def _looks_outward(self, args: dict) -> bool:
        haystack = " ".join(_strings(args)).lower()
        return any(hint in haystack for hint in _OUTWARD_HINTS)

    def approve(
        self,
        name: str,
        args: dict,
        risk: Risk,
        prompt: Callable[[str], str] = input,
    ) -> bool:
        """DENY -> False; AUTO -> True; ASK -> auto_approve or interactive y/N."""
        if risk is Risk.DENY:
            return False
        if risk is Risk.AUTO:
            return True
        if self.config.auto_approve:
            return True
        answer = prompt(f"Approve {name} {args}? [y/N] ")
        return str(answer).strip().lower() in ("y", "yes")

    def audit(self, event: dict) -> None:
        """Append one JSON line to the audit log with an ISO timestamp."""
        path = self.config.audit_log
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {"ts": datetime.datetime.now().isoformat(), **event}
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


@dataclass
class _Hunk:
    lines: list[str] = field(default_factory=list)  # raw body lines: ' ', '-', '+' prefixed


@dataclass
class _FilePatch:
    path: str
    is_new: bool = False
    hunks: list[_Hunk] = field(default_factory=list)


def _parse(patch: str) -> list[_FilePatch]:
    """Parse a unified diff into per-file patches. Raises ValueError on malformed input."""
    files: list[_FilePatch] = []
    cur: _FilePatch | None = None
    pending_old_dev_null = False
    lines = patch.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("--- "):
            pending_old_dev_null = _strip_header(line[4:]) == "/dev/null"
            i += 1
            continue
        if line.startswith("+++ "):
            target = _strip_header(line[4:])
            if target == "/dev/null":
                raise ValueError("deleting files (+++ /dev/null) is not supported")
            cur = _FilePatch(path=target, is_new=pending_old_dev_null)
            files.append(cur)
            pending_old_dev_null = False
            i += 1
            continue
        if line.startswith("@@"):
            if cur is None:
                raise ValueError("hunk @@ appeared before any file header")
            hunk = _Hunk()
            i += 1
            while i < len(lines):
                body = lines[i]
                if body.startswith("@@") or body.startswith("--- ") or body.startswith("diff "):
                    break
                if body and body[0] in " +-":
                    hunk.lines.append(body)
                elif body == "":
                    hunk.lines.append(" ")  # bare blank line == context blank line
                elif body.startswith("\\"):
                    pass  # "\ No newline at end of file"
                else:
                    break
                i += 1
            cur.hunks.append(hunk)
            continue
        i += 1
    if not files:
        raise ValueError("no file headers (--- / +++) found in patch")
    return files


def _strip_header(path: str) -> str:
    """Strip a/ or b/ prefix and trailing tab-metadata from a diff header path."""
    path = path.split("\t", 1)[0].strip()
    if path.startswith(("a/", "b/")):
        path = path[2:]
    return path


def _apply_file(original: str, fp: _FilePatch) -> str:
    """Return the patched content for one file. Raises ValueError if context mismatches."""
    if fp.is_new:
        added: list[str] = []
        for hunk in fp.hunks:
            for ln in hunk.lines:
                if ln[0] == "+":
                    added.append(ln[1:])
                elif ln[0] == " " and ln[1:] == "":
                    added.append("")
                else:
                    raise ValueError("new-file hunk may only contain added lines")
        return "\n".join(added) + ("\n" if added else "")

    src = original.split("\n")
    trailing_nl = original.endswith("\n")
    if trailing_nl:
        src = src[:-1]

    result: list[str] = []
    pos = 0  # index into src already consumed/copied
    for hunk in fp.hunks:
        old_block = [ln[1:] for ln in hunk.lines if ln[0] in " -"]
        new_block = [ln[1:] for ln in hunk.lines if ln[0] in " +"]
        at = _find(src, old_block, pos)
        if at < 0:
            raise ValueError(
                f"hunk context not found in {fp.path}: {old_block[:1] or ['<empty>']}"
            )
        result.extend(src[pos:at])
        result.extend(new_block)
        pos = at + len(old_block)
    result.extend(src[pos:])
    return "\n".join(result) + ("\n" if trailing_nl else "")


def _find(src: list[str], block: list[str], start: int) -> int:
    """First index >= start where src matches block exactly. -1 if absent."""
    if not block:
        return start
    last = len(src) - len(block)
    for i in range(start, last + 1):
        if src[i : i + len(block)] == block:
            return i
    return -1


class ApplyPatchTool(Tool):
    name = "apply_patch"
    description = (
        "Apply a unified-diff patch to files on disk. Supports multiple files "
        "(--- a/path / +++ b/path headers), multiple @@ hunks per file, and "
        "new-file creation via '--- /dev/null'. Each file is patched atomically: "
        "context is verified before any write, so a bad hunk never corrupts a file."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "patch": {
                "type": "string",
                "description": "A unified-diff string spanning one or more files.",
            },
        },
        "required": ["patch"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            files = _parse(args["patch"])
        except Exception as e:
            return ToolResult(ok=False, error=f"parse error: {e}")

        staged: list[tuple[str, str]] = []  # (path, new_content)
        summary: list[str] = []
        for fp in files:
            if fp.is_new:
                if os.path.exists(fp.path):
                    return ToolResult(ok=False, error=f"cannot create {fp.path}: already exists")
                original = ""
            else:
                try:
                    with open(fp.path, encoding="utf-8") as f:
                        original = f.read()
                except Exception as e:
                    return ToolResult(ok=False, error=f"cannot read {fp.path}: {e}")
            try:
                new_content = _apply_file(original, fp)
            except Exception as e:
                return ToolResult(ok=False, error=str(e))
            staged.append((fp.path, new_content))
            verb = "create" if fp.is_new else "patch"
            summary.append(f"{verb} {fp.path} ({len(fp.hunks)} hunk(s))")

        for path, content in staged:
            try:
                parent = os.path.dirname(path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
            except Exception as e:
                return ToolResult(ok=False, error=f"write failed for {path}: {e}")

        total_hunks = sum(len(fp.hunks) for fp in files)
        return ToolResult(
            ok=True,
            output=f"Applied {total_hunks} hunk(s) across {len(files)} file(s):\n"
            + "\n".join(summary),
            meta={"files": [p for p, _ in staged], "hunks": total_hunks},
        )

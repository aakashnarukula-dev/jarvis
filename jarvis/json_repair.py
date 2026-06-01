"""Best-effort JSON repair for malformed LLM tool-call arguments.

Small/local models routinely emit slightly-broken JSON (markdown fences,
trailing commas, single quotes, python literals). These helpers try hard to
recover a dict so the agent loop stays reliable. Stdlib only.
"""
from __future__ import annotations

import ast
import json
import re

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")


def _strip_fences(text: str) -> str:
    """Pull the body out of a ```json ... ``` (or bare ``` ... ```) block."""
    m = _FENCE_RE.search(text)
    return m.group(1) if m else text


def _first_balanced_object(text: str) -> str | None:
    """Return the first balanced ``{...}`` block, ignoring braces in strings."""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_str = False
    quote = ""
    escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                in_str = False
            continue
        if ch in "\"'":
            in_str = True
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def _single_to_double_quotes(text: str) -> str:
    """Swap single quotes for double quotes outside of existing double strings."""
    out: list[str] = []
    in_dq = False
    escaped = False
    for ch in text:
        if in_dq:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_dq = False
            continue
        if ch == '"':
            in_dq = True
            out.append(ch)
        elif ch == "'":
            out.append('"')
        else:
            out.append(ch)
    return "".join(out)


def repair_json(text: str) -> dict | None:
    """Try hard to extract a dict from messy LLM output. Returns None on failure."""
    if not isinstance(text, str):
        return None

    candidate = _first_balanced_object(_strip_fences(text))
    if candidate is None:
        return None

    try:
        result = json.loads(candidate)
        return result if isinstance(result, dict) else None
    except (TypeError, ValueError):
        pass

    fixed = _TRAILING_COMMA_RE.sub(r"\1", candidate)
    fixed = _single_to_double_quotes(fixed)
    fixed = _TRAILING_COMMA_RE.sub(r"\1", fixed)
    try:
        result = json.loads(fixed)
        if isinstance(result, dict):
            return result
    except (TypeError, ValueError):
        pass

    try:
        result = ast.literal_eval(candidate)
    except (ValueError, SyntaxError, TypeError):
        return None
    return result if isinstance(result, dict) else None


def safe_args(arguments) -> dict:
    """Coerce a tool-call arguments value (str/dict/None) into a dict. Never raises."""
    if isinstance(arguments, dict):
        return arguments
    if not arguments or not isinstance(arguments, str):
        return {}
    try:
        result = json.loads(arguments)
        if isinstance(result, dict):
            return result
    except (TypeError, ValueError):
        pass
    return repair_json(arguments) or {}

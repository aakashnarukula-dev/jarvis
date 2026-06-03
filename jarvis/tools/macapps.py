from __future__ import annotations

import glob
import os
import subprocess
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


def _escape(s: str) -> str:
    """Escape backslashes and double-quotes for safe embedding in AppleScript."""
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _find_app(query: str) -> str | None:
    """Best-effort path to an installed .app whose name matches ``query``.

    Handles real-world names like "Adobe Photoshop 2026" when the user says
    just "Photoshop": matches on substring, then on all-tokens-present."""
    q = query.lower().strip().removesuffix(".app")
    paths: set[str] = set()
    try:
        out = subprocess.run(
            ["mdfind", "kMDItemContentType == 'com.apple.application-bundle'"],
            capture_output=True, text=True, timeout=5).stdout
        paths.update(p for p in out.splitlines() if p.endswith(".app"))
    except Exception:
        pass
    for d in ("/Applications", os.path.expanduser("~/Applications"),
              "/System/Applications", "/System/Applications/Utilities"):
        paths.update(glob.glob(os.path.join(d, "*.app")))

    def name(p: str) -> str:
        return os.path.basename(p)[:-4].lower()

    cands = [p for p in paths if q in name(p)]
    if not cands:
        toks = q.split()
        cands = [p for p in paths if toks and all(t in name(p) for t in toks)]
    if not cands:
        return None
    # prefer an exact/startswith hit, then the shortest name
    cands.sort(key=lambda p: (name(p) != q, not name(p).startswith(q), len(name(p))))
    return cands[0]


def _run_osascript(script: str) -> ToolResult:
    try:
        proc = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True
        )
        if proc.returncode != 0:
            return ToolResult(ok=False, error=(proc.stderr or "").strip() or "osascript failed")
        return ToolResult(ok=True, output=(proc.stdout or "").strip())
    except Exception as e:
        return ToolResult(ok=False, error=str(e))


class OpenAppTool(Tool):
    name = "open_app"
    description = (
        "Open (launch / focus) a macOS application by name. A partial name works "
        "— 'Photoshop' resolves to 'Adobe Photoshop 2026'."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "app": {"type": "string", "description": "Application name, e.g. 'Safari' or 'Photoshop'."},
        },
        "required": ["app"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        app = args["app"]
        try:
            proc = subprocess.run(["open", "-a", app], capture_output=True, text=True)
            if proc.returncode == 0:
                return ToolResult(ok=True, output=f"Opened {app}")
            # exact name missed (e.g. "Photoshop" vs "Adobe Photoshop 2026") -> fuzzy
            match = _find_app(app)
            if match:
                proc2 = subprocess.run(["open", match], capture_output=True, text=True)
                if proc2.returncode == 0:
                    return ToolResult(ok=True, output=f"Opened {os.path.basename(match)[:-4]}")
                return ToolResult(ok=False, error=(proc2.stderr or "").strip() or "open failed")
            return ToolResult(
                ok=False,
                error=f"No installed application matching '{app}'. "
                      f"{(proc.stderr or '').strip()}")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class CloseAppTool(Tool):
    name = "close_app"
    description = (
        "Close / quit a running macOS application by name. A partial name works "
        "— 'Photoshop' resolves to 'Adobe Photoshop 2026'. Use this to close apps."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "app": {"type": "string", "description": "Application name, e.g. 'Safari' or 'Photoshop'."},
        },
        "required": ["app"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        app = args["app"]
        name = app
        match = _find_app(app)  # resolve "Photoshop" -> "Adobe Photoshop 2026"
        if match:
            name = os.path.basename(match)[:-4]
        # AppleScript quit is graceful (lets the app prompt to save unsaved work).
        result = _run_osascript(f'tell application "{_escape(name)}" to quit')
        if result.ok:
            return ToolResult(ok=True, output=f"Closed {name}")
        # Fallback for apps that don't take the quit Apple event: ask System Events.
        fb = _run_osascript(
            f'tell application "System Events" to '
            f'tell (every process whose name contains "{_escape(name)}") to quit')
        if fb.ok:
            return ToolResult(ok=True, output=f"Closed {name}")
        return ToolResult(ok=False, error=result.error or fb.error or "could not close app")


class NotificationTool(Tool):
    name = "notify"
    description = "Show a macOS notification banner with a title and message."
    input_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Notification title."},
            "message": {"type": "string", "description": "Notification body text."},
        },
        "required": ["title", "message"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        title = _escape(args["title"])
        message = _escape(args["message"])
        script = f'display notification "{message}" with title "{title}"'
        result = _run_osascript(script)
        if result.ok and not result.output:
            return ToolResult(ok=True, output="Notification displayed")
        return result


class CreateNoteTool(Tool):
    name = "create_note"
    description = "Create a new note in the macOS Notes app."
    input_schema = {
        "type": "object",
        "properties": {
            "body": {"type": "string", "description": "Body text of the note."},
            "title": {"type": "string", "description": "Optional note title."},
        },
        "required": ["body"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        body = args["body"]
        title = args.get("title")
        content = f"{title}\n{body}" if title else body
        content = _escape(content)
        script = (
            'tell application "Notes" to make new note '
            f'at folder "Notes" with properties {{body:"{content}"}}'
        )
        result = _run_osascript(script)
        if result.ok and not result.output:
            return ToolResult(ok=True, output="Note created")
        return result


class CalendarEventTool(Tool):
    name = "calendar_event"
    description = "Create a calendar event with a title and start/end date-times."
    input_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Event summary/title."},
            "start": {"type": "string", "description": "Start date-time string."},
            "end": {"type": "string", "description": "Optional end date-time string."},
        },
        "required": ["title", "start"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        title = _escape(args["title"])
        start = _escape(args["start"])
        end = _escape(args["end"]) if args.get("end") else None
        start_clause = f'set sd to date "{start}"'
        if end:
            end_clause = f'set ed to date "{end}"'
        else:
            end_clause = "set ed to sd + (60 * 60)"
        script = (
            'tell application "Calendar"\n'
            f"{start_clause}\n"
            f"{end_clause}\n"
            "tell calendar 1\n"
            f'make new event with properties {{summary:"{title}", start date:sd, end date:ed}}\n'
            "end tell\n"
            "end tell"
        )
        result = _run_osascript(script)
        if result.ok and not result.output:
            return ToolResult(ok=True, output="Event created")
        return result


class SendIMessageTool(Tool):
    name = "send_imessage"
    description = "Send an iMessage to a contact or phone number via the Messages app."
    input_schema = {
        "type": "object",
        "properties": {
            "to": {"type": "string", "description": "Recipient handle (phone, email, or contact)."},
            "text": {"type": "string", "description": "Message text to send."},
        },
        "required": ["to", "text"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        to = _escape(args["to"])
        text = _escape(args["text"])
        script = (
            'tell application "Messages"\n'
            "set targetService to 1st service whose service type = iMessage\n"
            f'set targetBuddy to buddy "{to}" of targetService\n'
            f'send "{text}" to targetBuddy\n'
            "end tell"
        )
        result = _run_osascript(script)
        if result.ok and not result.output:
            return ToolResult(ok=True, output=f"Message sent to {args['to']}")
        return result

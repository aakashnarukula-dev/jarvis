from __future__ import annotations

import subprocess
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


def _escape(s: str) -> str:
    """Escape backslashes and double-quotes for safe embedding in AppleScript."""
    return s.replace("\\", "\\\\").replace('"', '\\"')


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
    description = "Open (launch / focus) a macOS application by name."
    input_schema = {
        "type": "object",
        "properties": {
            "app": {"type": "string", "description": "Application name, e.g. 'Safari'."},
        },
        "required": ["app"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        app = args["app"]
        try:
            proc = subprocess.run(["open", "-a", app], capture_output=True, text=True)
            if proc.returncode != 0:
                return ToolResult(
                    ok=False, error=(proc.stderr or "").strip() or "open failed"
                )
            return ToolResult(ok=True, output=f"Opened {app}")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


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

from __future__ import annotations

import base64
from email.message import EmailMessage
from typing import Any

from jarvis import config
from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

# Tier 0 of the fast-path ladder (see jarvis.fastpath). Hitting Google's REST
# APIs directly is an order of magnitude faster and more reliable than driving
# Gmail/Calendar through the DOM (Tier 2) or pixel/computer-use (Tier 3): one
# authenticated HTTPS round-trip versus a full browser launch, page load and
# scrape. Always prefer these tools over the browser when the task is reachable
# via the API.
FAST_PATH_RATIONALE = (
    "Tier 0 (API): direct Google REST calls skip the browser entirely — a single "
    "authenticated request instead of launching Chromium and scraping the DOM. "
    "Prefer these over browser/computer-use tools whenever the API covers the task."
)

NOT_CONFIGURED = (
    "Google API not configured: place OAuth creds at "
    "~/.jarvis/google_credentials.json and install google-api-python-client"
)

_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/contacts.readonly",  # Contacts import
]

_CREDENTIALS_FILE = config.HOME / "google_credentials.json"
_TOKEN_FILE = config.HOME / "google_token.json"

SETUP_INSTRUCTIONS = (
    "To connect Google, create a one-time OAuth client (Google requires every app "
    "to register its own):\n"
    "  1. console.cloud.google.com -> create/select a project\n"
    "  2. APIs & Services -> enable Gmail API, Google Calendar API, People API\n"
    "  3. OAuth consent screen -> External -> add yourself as a Test user\n"
    "  4. Credentials -> Create OAuth client ID -> Desktop app -> Download JSON\n"
    f"  5. Save it as {_CREDENTIALS_FILE}\n"
    "Then run:  python -m jarvis login"
)


def status() -> str:
    """One-line Google connection status."""
    if not _CREDENTIALS_FILE.exists():
        return "not configured (no OAuth client credentials)"
    return "signed in" if _TOKEN_FILE.exists() else \
        "client set up, not signed in (run: python -m jarvis login)"


def login() -> str:
    """Run the Google OAuth consent flow once (opens a browser) and store the
    token, so Gmail / Calendar / Contacts all work afterwards."""
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        return 'install google libs first:  pip install -e ".[google]"'
    if not _CREDENTIALS_FILE.exists():
        return SETUP_INSTRUCTIONS
    try:
        import os
        flow = InstalledAppFlow.from_client_secrets_file(str(_CREDENTIALS_FILE), _SCOPES)
        creds = flow.run_local_server(port=0)
        _TOKEN_FILE.write_text(creds.to_json())
        os.chmod(_TOKEN_FILE, 0o600)  # token is sensitive -> user-only
        return "signed in to Google — Gmail, Calendar and Contacts are now connected."
    except Exception as e:
        return f"login failed: {e}"


def _service(api: str, version: str):
    """Build an authenticated Google API client.

    Lazy-imports the google libs and loads/refreshes OAuth creds from
    ~/.jarvis. Raises ImportError if libs are absent and FileNotFoundError if
    no credentials file is present; callers map both to NOT_CONFIGURED.
    """
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    if not _CREDENTIALS_FILE.exists():
        raise FileNotFoundError(NOT_CONFIGURED)

    creds = None
    if _TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(_TOKEN_FILE), _SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(_CREDENTIALS_FILE), _SCOPES
            )
            creds = flow.run_local_server(port=0)
        _TOKEN_FILE.write_text(creds.to_json())

    return build(api, version, credentials=creds, cache_discovery=False)


def _guard(fn):
    """Run ``fn`` mapping missing libs/creds to a friendly NOT_CONFIGURED result."""
    try:
        return fn()
    except (ImportError, FileNotFoundError):
        return ToolResult(ok=False, error=NOT_CONFIGURED)
    except Exception as e:  # pragma: no cover - network/API errors
        return ToolResult(ok=False, error=str(e))


class GmailSearchTool(Tool):
    name = "gmail_search"
    description = "Search Gmail and return matching messages (subject, from, snippet)."
    input_schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Gmail search query."},
            "max": {"type": "integer", "description": "Max messages to return (default 10)."},
        },
        "required": ["query"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        def _do() -> ToolResult:
            svc = _service("gmail", "v1")
            max_results = int(args.get("max", 10))
            listed = (
                svc.users()
                .messages()
                .list(userId="me", q=args["query"], maxResults=max_results)
                .execute()
            )
            lines: list[str] = []
            for ref in listed.get("messages", []):
                msg = (
                    svc.users()
                    .messages()
                    .get(
                        userId="me",
                        id=ref["id"],
                        format="metadata",
                        metadataHeaders=["Subject", "From"],
                    )
                    .execute()
                )
                headers = {
                    h["name"]: h["value"]
                    for h in msg.get("payload", {}).get("headers", [])
                }
                lines.append(
                    f"From: {headers.get('From', '?')}\n"
                    f"Subject: {headers.get('Subject', '(no subject)')}\n"
                    f"{msg.get('snippet', '')}"
                )
            output = "\n\n".join(lines) if lines else "No matching messages."
            return ToolResult(ok=True, output=output, meta={"count": len(lines)})

        return _guard(_do)


class GmailSendTool(Tool):
    name = "gmail_send"
    description = "Send an email from the authenticated Gmail account."
    input_schema = {
        "type": "object",
        "properties": {
            "to": {"type": "string", "description": "Recipient email address."},
            "subject": {"type": "string", "description": "Email subject."},
            "body": {"type": "string", "description": "Plain-text email body."},
        },
        "required": ["to", "subject", "body"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        def _do() -> ToolResult:
            svc = _service("gmail", "v1")
            msg = EmailMessage()
            msg["To"] = args["to"]
            msg["Subject"] = args["subject"]
            msg.set_content(args["body"])
            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
            sent = (
                svc.users()
                .messages()
                .send(userId="me", body={"raw": raw})
                .execute()
            )
            return ToolResult(
                ok=True,
                output=f"Sent to {args['to']} (id={sent.get('id')})",
                meta={"id": sent.get("id")},
            )

        return _guard(_do)


class CalendarListTool(Tool):
    name = "calendar_list"
    description = "List upcoming events from the primary Google Calendar."
    input_schema = {
        "type": "object",
        "properties": {
            "days": {
                "type": "integer",
                "description": "Look-ahead window in days (default 7).",
            },
        },
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        def _do() -> ToolResult:
            from datetime import datetime, timedelta, timezone

            svc = _service("calendar", "v3")
            days = int(args.get("days", 7))
            now = datetime.now(timezone.utc)
            events = (
                svc.events()
                .list(
                    calendarId="primary",
                    timeMin=now.isoformat(),
                    timeMax=(now + timedelta(days=days)).isoformat(),
                    singleEvents=True,
                    orderBy="startTime",
                )
                .execute()
            )
            lines: list[str] = []
            for ev in events.get("items", []):
                start = ev.get("start", {})
                when = start.get("dateTime") or start.get("date", "?")
                lines.append(f"{when}  {ev.get('summary', '(no title)')}")
            output = "\n".join(lines) if lines else "No upcoming events."
            return ToolResult(ok=True, output=output, meta={"count": len(lines)})

        return _guard(_do)


class CalendarCreateTool(Tool):
    name = "calendar_create"
    description = "Create an event on the primary Google Calendar."
    input_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Event title."},
            "start": {
                "type": "string",
                "description": "Start time, RFC3339 (e.g. 2026-06-01T15:00:00-07:00).",
            },
            "end": {
                "type": "string",
                "description": "End time, RFC3339. Defaults to start + 1h.",
            },
        },
        "required": ["title", "start"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK

    def run(self, args: dict[str, Any]) -> ToolResult:
        def _do() -> ToolResult:
            from datetime import datetime, timedelta

            svc = _service("calendar", "v3")
            start = args["start"]
            end = args.get("end")
            if not end:
                end = (
                    datetime.fromisoformat(start) + timedelta(hours=1)
                ).isoformat()
            body = {
                "summary": args["title"],
                "start": {"dateTime": start},
                "end": {"dateTime": end},
            }
            created = (
                svc.events().insert(calendarId="primary", body=body).execute()
            )
            return ToolResult(
                ok=True,
                output=f"Created '{args['title']}' ({created.get('htmlLink', '')})",
                meta={"id": created.get("id")},
            )

        return _guard(_do)

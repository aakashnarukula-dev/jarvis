from __future__ import annotations

import subprocess
from typing import Any
from urllib.parse import quote_plus, urlencode

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


def _open(url: str) -> ToolResult:
    """Open ``url`` in the default handler and return it."""
    try:
        subprocess.run(["open", url])
    except Exception as e:
        return ToolResult(ok=False, error=str(e))
    return ToolResult(ok=True, output=url)


class FlightsDeeplinkTool(Tool):
    name = "flights_url"
    description = "Build and open a Google Flights search for a route and optional date."
    input_schema = {
        "type": "object",
        "properties": {
            "origin": {"type": "string", "description": "Origin city or airport."},
            "destination": {"type": "string", "description": "Destination city or airport."},
            "date": {"type": "string", "description": "Optional departure date, e.g. 2026-07-04."},
        },
        "required": ["origin", "destination"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        origin = args["origin"]
        destination = args["destination"]
        date = args.get("date")
        query = f"Flights from {origin} to {destination}"
        if date:
            query += f" on {date}"
        url = "https://www.google.com/travel/flights?q=" + quote_plus(query)
        return _open(url)


class MapsDeeplinkTool(Tool):
    name = "maps_url"
    description = "Build and open Google Maps directions to a destination from an optional origin."
    input_schema = {
        "type": "object",
        "properties": {
            "destination": {"type": "string", "description": "Where to navigate to."},
            "origin": {"type": "string", "description": "Optional starting point."},
        },
        "required": ["destination"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        destination = args["destination"]
        origin = args.get("origin", "")
        params = urlencode({"saddr": origin, "daddr": destination})
        url = "https://www.google.com/maps?" + params
        return _open(url)


class CalendarDeeplinkTool(Tool):
    name = "calendar_event_url"
    description = "Build and open a prefilled Google Calendar event creation page."
    input_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Event title."},
            "start": {"type": "string", "description": "Start time, e.g. 20260704T130000Z."},
            "end": {"type": "string", "description": "Optional end time; defaults to start."},
        },
        "required": ["title", "start"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        title = args["title"]
        start = args["start"]
        end = args.get("end") or start
        params = urlencode(
            {
                "action": "TEMPLATE",
                "text": title,
                "dates": f"{start}/{end}",
            }
        )
        url = "https://calendar.google.com/calendar/render?" + params
        return _open(url)

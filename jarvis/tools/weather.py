from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult


class WeatherTool(Tool):
    name = "weather"
    description = (
        "Get the CURRENT weather and today's forecast for a city. Use this for any "
        "weather question (it returns real live data — temperature, conditions, "
        "feels-like, humidity, wind, and today's high/low)."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "city": {"type": "string", "description": "City name, e.g. 'Hyderabad'."},
        },
        "required": ["city"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        city = (args.get("city") or "").strip()
        if not city:
            return ToolResult(ok=False, error="no city given")
        url = f"https://wttr.in/{urllib.parse.quote(city)}?format=j1"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "curl/8.0"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            cur = (data.get("current_condition") or [{}])[0]
            today = (data.get("weather") or [{}])[0]
            desc = (cur.get("weatherDesc") or [{}])[0].get("value", "").strip()
            summary = (
                f"{city.title()}: {cur.get('temp_C','?')}°C"
                f"{f' ({desc})' if desc else ''}, feels like {cur.get('FeelsLikeC','?')}°C, "
                f"humidity {cur.get('humidity','?')}%, wind {cur.get('windspeedKmph','?')} km/h. "
                f"Today {today.get('mintempC','?')}–{today.get('maxtempC','?')}°C."
            )
            return ToolResult(ok=True, output=summary)
        except Exception as e:
            return ToolResult(ok=False, error=f"weather lookup failed: {e}")

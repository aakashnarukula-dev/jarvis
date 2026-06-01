from __future__ import annotations

import subprocess
import time
from typing import Any

from jarvis.perception import Perception
from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

APP = "WhatsApp"
_BUNDLE = "net.whatsapp.WhatsApp"


def _activate() -> None:
    subprocess.run(["osascript", "-e", f'tell application id "{_BUNDLE}" to activate'],
                   capture_output=True)
    time.sleep(0.8)


def _compose_box(p: Perception):
    for e in p.elements(app=APP, limit=600):
        if e["role"] == "AXTextArea" and e.get("x") is not None:
            return e
    return None


class WhatsAppReadTool(Tool):
    """Read recent messages from the open WhatsApp chat (or a named contact) on
    the Mac app, via the Accessibility tree. Fully local."""

    name = "whatsapp_read"
    description = ("Read recent WhatsApp messages from the currently open chat, or from "
                   "a named contact, in the Mac app (local, via Accessibility).")
    input_schema = {"type": "object", "properties": {"contact": {"type": "string"}}}

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            p = Perception()
            _activate()
            if args.get("contact"):
                if not p.click_label(args["contact"], app=APP):
                    return ToolResult(ok=False, error=f"contact {args['contact']!r} not found")
                time.sleep(0.8)
            msgs = []
            for e in p.elements(app=APP, limit=600):
                label = (e.get("title") or e.get("value") or "")
                if e["role"] == "AXButton" and "message" in label.lower():
                    msgs.append(label.strip())
            return ToolResult(ok=True, output="\n".join(msgs[-20:]) or "(no messages read)")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class WhatsAppSendTool(Tool):
    """Send a WhatsApp message via the Mac app — to a named contact or the open
    chat. Uses Accessibility + clipboard paste so Telugu / Tenglish / emoji work."""

    name = "whatsapp_send"
    description = ("Send a WhatsApp message via the Mac app to a named contact (or the "
                   "currently open chat). Local; supports English, Telugu and Tenglish.")
    input_schema = {
        "type": "object",
        "properties": {"text": {"type": "string"}, "contact": {"type": "string"}},
        "required": ["text"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.ASK  # outward message -> always approved

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            import pyautogui
        except Exception:
            return ToolResult(ok=False, error="install pyautogui: pip install pyautogui")
        try:
            p = Perception()
            _activate()
            if args.get("contact"):
                if not p.click_label(args["contact"], app=APP):
                    return ToolResult(ok=False, error=f"contact {args['contact']!r} not found")
                time.sleep(0.8)
            box = _compose_box(p)
            if box is None:
                return ToolResult(ok=False, error="compose box not found (open a chat first)")
            cx = box["x"] + (box.get("w") or 0) / 2
            cy = box["y"] + (box.get("h") or 0) / 2
            subprocess.run(["pbcopy"], input=args["text"].encode())
            pyautogui.click(cx, cy)
            time.sleep(0.4)
            pyautogui.hotkey("command", "v")
            time.sleep(0.4)
            pyautogui.press("enter")
            time.sleep(0.6)
            return ToolResult(ok=True, output=f"sent: {args['text'][:60]}")
        except Exception as e:
            return ToolResult(ok=False, error=str(e))

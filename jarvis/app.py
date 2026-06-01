from __future__ import annotations

from jarvis.agent import Agent
from jarvis.config import Config
from jarvis.memory import Memory
from jarvis.router import ModelRouter
from jarvis.safety import SafetyGate
from jarvis.tools.base import ToolBus
from jarvis.tools.code import PythonTool
from jarvis.tools.files import (
    EditFileTool,
    ListDirTool,
    ReadFileTool,
    WriteFileTool,
)
from jarvis.tools.shell import ShellTool


def _register_optional(bus: ToolBus) -> None:
    """Register the broader tool tiers. Each group is import-guarded so a
    missing optional dep never breaks the core bus; the tools themselves
    return a helpful error at call time if their dep/creds are absent."""
    tools: list = []
    try:
        from jarvis.tools.macapps import (
            CalendarEventTool, CreateNoteTool, NotificationTool,
            OpenAppTool, SendIMessageTool,
        )
        tools += [OpenAppTool(), NotificationTool(), CreateNoteTool(),
                  CalendarEventTool(), SendIMessageTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.context import (
            ActiveAppTool, ClipboardReadTool, ClipboardWriteTool,
        )
        tools += [ClipboardReadTool(), ClipboardWriteTool(), ActiveAppTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.browser import BrowserActionTool, BrowserNavigateTool
        tools += [BrowserNavigateTool(), BrowserActionTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.computer import (
            ClickTool, KeyPressTool, ScreenshotTool, TypeTextTool,
        )
        tools += [ScreenshotTool(), ClickTool(), TypeTextTool(), KeyPressTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.google import (
            CalendarCreateTool, CalendarListTool, GmailSearchTool, GmailSendTool,
        )
        tools += [GmailSearchTool(), GmailSendTool(),
                  CalendarListTool(), CalendarCreateTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.web import WebFetchTool, WebSearchTool
        tools += [WebSearchTool(), WebFetchTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.patch import ApplyPatchTool
        tools += [ApplyPatchTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.process import (
            ProcessListTool, ProcessLogsTool, ProcessStartTool, ProcessStopTool,
        )
        tools += [ProcessStartTool(), ProcessListTool(),
                  ProcessLogsTool(), ProcessStopTool()]
    except Exception:
        pass
    try:
        from jarvis.mcp import load_mcp_tools
        tools += load_mcp_tools()  # [] unless ~/.jarvis/mcp.json + mcp SDK present
    except Exception:
        pass
    for t in tools:
        bus.register(t)


def default_bus(config: Config) -> ToolBus:
    bus = ToolBus()
    for t in (ReadFileTool(), WriteFileTool(), EditFileTool(), ListDirTool(),
              ShellTool(cwd=str(config.workspace)), PythonTool()):
        bus.register(t)
    _register_optional(bus)
    return bus


def build_agent(config: Config | None = None, auto_approve: bool = False) -> Agent:
    config = config or Config()
    config.auto_approve = auto_approve
    return Agent(
        config,
        ModelRouter(config),
        default_bus(config),
        SafetyGate(config),
        Memory(config),
    )

from __future__ import annotations

from jarvis.agent import Agent
from jarvis.config import HOME, Config
from jarvis.curator import SkillUsage
from jarvis.embeddings import Embedder
from jarvis.fastpath import MacroCache
from jarvis.learning import Reflection
from jarvis.memory import Memory
from jarvis.preferences import Preferences
from jarvis.router import ModelRouter
from jarvis.safety import SafetyGate
from jarvis.skills import SkillManager
from jarvis.tools.agent_tools import RememberTool, SaveSkillTool
from jarvis.tools.clarify import ClarifyTool
from jarvis.tools.session_search import SessionSearchTool
from jarvis.usermodel import UserModel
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
            CalendarEventTool, CloseAppTool, CreateNoteTool, NotificationTool,
            OpenAppTool, SendIMessageTool,
        )
        tools += [OpenAppTool(), CloseAppTool(), NotificationTool(),
                  CreateNoteTool(), CalendarEventTool(), SendIMessageTool()]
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
        from jarvis.tools.screen_record import SaveScreenshotTool, ScreenRecordTool
        tools += [SaveScreenshotTool(), ScreenRecordTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.screenshotx import TakeScreenshotTool
        tools += [TakeScreenshotTool()]  # user's preferred screenshot app
    except Exception:
        pass
    try:
        from jarvis.tools.weather import WeatherTool
        tools += [WeatherTool()]  # real live weather (wttr.in, no key)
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
    try:
        from jarvis.tools.vision_tool import SeeTool
        tools += [SeeTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.speak import SpeakTool
        tools += [SpeakTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.deeplink import (
            CalendarDeeplinkTool, FlightsDeeplinkTool, MapsDeeplinkTool,
        )
        tools += [FlightsDeeplinkTool(), MapsDeeplinkTool(), CalendarDeeplinkTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.image_gen import ImageGenTool
        tools += [ImageGenTool()]
    except Exception:
        pass
    try:
        from jarvis.skillpack import UseSkillTool
        tools += [UseSkillTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.screen import ClickElementTool, ReadScreenTool, TypeIntoTool
        tools += [ReadScreenTool(), ClickElementTool(), TypeIntoTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.applescript import RunAppleScriptTool
        tools += [RunAppleScriptTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.chrome import (
            ChromeActiveTabTool, ChromeListTabsTool, ChromeOpenTool, ChromeRunJSTool,
        )
        tools += [ChromeListTabsTool(), ChromeActiveTabTool(), ChromeOpenTool(), ChromeRunJSTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.notes import (
            NotesAppendTool, NotesListTool, NotesReadTool, NotesSearchTool,
        )
        tools += [NotesListTool(), NotesReadTool(), NotesSearchTool(), NotesAppendTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.pdf import (
            PdfExtractPagesTool, PdfMergeTool, PdfReadTool, PdfSplitTool,
        )
        tools += [PdfReadTool(), PdfMergeTool(), PdfSplitTool(), PdfExtractPagesTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.whatsapp_mac import WhatsAppReadTool, WhatsAppSendTool
        tools += [WhatsAppReadTool(), WhatsAppSendTool()]
    except Exception:
        pass
    try:
        from jarvis.tools.canvas import CanvasRenderTool
        tools += [CanvasRenderTool()]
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


def build_agent(config: Config | None = None, auto_approve: bool = False, *,
                learn: bool = True, include_delegate: bool = True,
                reflect: bool = True, max_steps: int = 10) -> Agent:
    # reflect=False + low max_steps => snappy agent (no critique retry, no
    # post-turn lesson LLM call) — used for the voice path.
    try:
        from jarvis.secrets import load_into_env
        load_into_env()  # pull stored credentials (Keychain) into env before model detection
    except Exception:
        pass
    config = config or Config()
    config.auto_approve = auto_approve
    router = ModelRouter(config)
    memory = Memory(config, embedder=Embedder())
    skills = SkillManager(config)
    preferences = Preferences(config)

    bus = default_bus(config)
    bus.register(RememberTool(memory))
    bus.register(SaveSkillTool(skills))
    bus.register(ClarifyTool(preferences))  # prompt=None -> safe default; REPL sets input
    bus.register(SessionSearchTool(memory))  # recall past conversations
    if include_delegate:
        try:
            from jarvis.tools.code_rpc import CodeRpcTool
            from jarvis.tools.delegate import DelegateTool
            from jarvis.tools.parallel_delegate import ParallelDelegateTool
            bus.register(DelegateTool())
            bus.register(ParallelDelegateTool(max_workers=4))  # parallel isolated subagents
            bus.register(CodeRpcTool().bind_bus(bus))  # programmatic tool calling (RPC scripts)
        except Exception:
            pass

    # Computer-use: read a NAMED app's window + the open browser page via AX.
    try:
        from jarvis.tools.screen import ReadAppTool
        bus.register(ReadAppTool())
    except Exception:
        pass
    try:
        from jarvis.tools.browser_read import BrowserReadTool
        bus.register(BrowserReadTool())
    except Exception:
        pass

    # Self-improving loop + inferred commitments (run from the agent's _finish).
    background_review = None
    try:
        from jarvis.learning_loop import BackgroundReview
        background_review = BackgroundReview(router, memory, skills)
    except Exception:
        pass
    commitments = None
    try:
        from jarvis.commitments import Commitments
        commitments = Commitments(router, config=config)
    except Exception:
        pass

    perception = None
    try:
        from jarvis.perception import Perception
        perception = Perception()
    except Exception:
        perception = None

    return Agent(
        config, router, bus, SafetyGate(config), memory, max_steps=max_steps,
        reflection=Reflection(config, router) if reflect else None,
        skills=skills,
        macro=MacroCache(path=str(HOME / "macros.json")),
        perception=perception,
        preferences=preferences,
        usermodel=UserModel(config, router),
        skill_usage=SkillUsage(),
        background_review=background_review,
        commitments=commitments,
        learn=learn,
    )

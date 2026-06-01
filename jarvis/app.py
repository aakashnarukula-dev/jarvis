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


def default_bus(config: Config) -> ToolBus:
    bus = ToolBus()
    bus.register(ReadFileTool())
    bus.register(WriteFileTool())
    bus.register(EditFileTool())
    bus.register(ListDirTool())
    bus.register(ShellTool(cwd=str(config.workspace)))
    bus.register(PythonTool())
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

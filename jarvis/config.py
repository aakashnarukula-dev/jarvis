from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

HOME = Path(os.path.expanduser("~/.jarvis"))
HOME.mkdir(parents=True, exist_ok=True)


def _detect_models() -> tuple[str, str]:
    """Pick (cheap, strong) models from whatever is available.

    Cloud key present -> use it for strong reasoning; otherwise fall back to
    a local Ollama model so the agent stays fully local + free by default.
    """
    cheap = os.environ.get("JARVIS_MODEL_CHEAP")
    strong = os.environ.get("JARVIS_MODEL_STRONG")
    if cheap and strong:
        return cheap, strong
    if os.environ.get("ANTHROPIC_API_KEY"):
        return (cheap or "anthropic/claude-haiku-4-5",
                strong or "anthropic/claude-opus-4-8")
    if os.environ.get("OPENAI_API_KEY"):
        return (cheap or "gpt-4o-mini", strong or "gpt-4o")
    # ollama_chat/ (not ollama/) is the chat endpoint LiteLLM uses for tool calling.
    # Local models proved unusable for tool-calling here, so the free default for
    # BOTH tiers is the Ollama Cloud gpt-oss:120b (free tier, reliable tools).
    cheap_default = os.environ.get("JARVIS_OLLAMA_MODEL", "ollama_chat/gpt-oss:120b-cloud")
    strong_default = os.environ.get("JARVIS_OLLAMA_STRONG", "ollama_chat/gpt-oss:120b-cloud")
    return (cheap or cheap_default, strong or strong_default)


@dataclass
class Config:
    cheap_model: str = ""
    strong_model: str = ""
    audit_log: Path = HOME / "audit.jsonl"
    memory_db: Path = HOME / "memory.db"
    workspace: Path = field(default_factory=Path.cwd)
    auto_approve: bool = False  # if True, ASK-tier auto-approved (DENY still blocks)
    egress_allowlist: list[str] = field(
        default_factory=lambda: [
            "api.anthropic.com", "api.openai.com",
            "localhost", "127.0.0.1", "::1",
        ]
    )

    def __post_init__(self) -> None:
        if not self.cheap_model or not self.strong_model:
            c, s = _detect_models()
            self.cheap_model = self.cheap_model or c
            self.strong_model = self.strong_model or s

"""Curated LLM model catalog + per-model API-key logic.

A single source of truth for the model picker in the Desktop GUI. Each entry is a
LiteLLM model id with its display label, provider, and the env var that holds its
API key (``key_env``). ``key_env=None`` means the model is fully local (Ollama
local) and needs no credential.

Key presence is resolved against the live process environment first (Jarvis loads
Keychain secrets into ``os.environ`` at startup via ``jarvis.secrets.load_into_env``)
and falls back to the on-disk secret-names index so a key saved this session but
not yet exported is still recognized. Secret VALUES are never read or returned here.
"""
from __future__ import annotations

import os

# Curated catalog — current as of June 2026. Ordered by provider, then by
# capability/cost within a provider. ``local=True`` runs on-device for free.
CATALOG: list[dict] = [
    # Anthropic
    {"id": "anthropic/claude-opus-4-8", "label": "Claude Opus 4.8",
     "provider": "Anthropic", "key_env": "ANTHROPIC_API_KEY", "local": False,
     "note": "best coding/agentic"},
    {"id": "anthropic/claude-sonnet-4-6", "label": "Claude Sonnet 4.6",
     "provider": "Anthropic", "key_env": "ANTHROPIC_API_KEY", "local": False,
     "note": "~98% Opus quality, cheaper"},
    {"id": "anthropic/claude-haiku-4-5", "label": "Claude Haiku 4.5",
     "provider": "Anthropic", "key_env": "ANTHROPIC_API_KEY", "local": False,
     "note": "fast & cheap"},
    # OpenAI
    {"id": "openai/gpt-5.5", "label": "GPT-5.5",
     "provider": "OpenAI", "key_env": "OPENAI_API_KEY", "local": False,
     "note": "agentic, tool use"},
    {"id": "openai/gpt-5", "label": "GPT-5",
     "provider": "OpenAI", "key_env": "OPENAI_API_KEY", "local": False,
     "note": ""},
    {"id": "openai/gpt-5-mini", "label": "GPT-5 mini",
     "provider": "OpenAI", "key_env": "OPENAI_API_KEY", "local": False,
     "note": "cheap"},
    # Google Gemini — agentic (function-calling) text models, current Jun 2026.
    {"id": "gemini/gemini-3.1-pro", "label": "Gemini 3.1 Pro",
     "provider": "Google Gemini", "key_env": "GEMINI_API_KEY", "local": False,
     "note": "reasoning leader · 2M ctx · ~$2/$12"},
    {"id": "gemini/gemini-3.5-flash", "label": "Gemini 3.5 Flash",
     "provider": "Google Gemini", "key_env": "GEMINI_API_KEY", "local": False,
     "note": "most intelligent agentic+coding · ~$1.5/$9"},
    {"id": "gemini/gemini-3-flash", "label": "Gemini 3 Flash",
     "provider": "Google Gemini", "key_env": "GEMINI_API_KEY", "local": False,
     "note": "new default Flash · best agentic per $ · ~$0.5/$3"},
    {"id": "gemini/gemini-3.1-flash-lite", "label": "Gemini 3.1 Flash-Lite",
     "provider": "Google Gemini", "key_env": "GEMINI_API_KEY", "local": False,
     "note": "cheapest new-gen agentic · ~$0.25/$1.5"},
    {"id": "gemini/gemini-2.5-pro", "label": "Gemini 2.5 Pro",
     "provider": "Google Gemini", "key_env": "GEMINI_API_KEY", "local": False,
     "note": "legacy flagship · ~$1.25/$10"},
    {"id": "gemini/gemini-2.5-flash", "label": "Gemini 2.5 Flash",
     "provider": "Google Gemini", "key_env": "GEMINI_API_KEY", "local": False,
     "note": "legacy · cheap · ~$0.3/$2.5"},
    {"id": "gemini/gemini-2.5-flash-lite", "label": "Gemini 2.5 Flash-Lite",
     "provider": "Google Gemini", "key_env": "GEMINI_API_KEY", "local": False,
     "note": "absolute cheapest · ~$0.1/$0.4"},
    # xAI
    {"id": "xai/grok-4", "label": "Grok 4",
     "provider": "xAI", "key_env": "XAI_API_KEY", "local": False, "note": ""},
    # DeepSeek
    {"id": "deepseek/deepseek-v4", "label": "DeepSeek V4",
     "provider": "DeepSeek", "key_env": "DEEPSEEK_API_KEY", "local": False,
     "note": ""},
    {"id": "deepseek/deepseek-r1", "label": "DeepSeek R1",
     "provider": "DeepSeek", "key_env": "DEEPSEEK_API_KEY", "local": False,
     "note": "reasoning"},
    # Mistral
    {"id": "mistral/mistral-large-latest", "label": "Mistral Large",
     "provider": "Mistral", "key_env": "MISTRAL_API_KEY", "local": False,
     "note": ""},
    # Ollama Cloud — the ONLY free model kept: reliable tool-calling, ~13s.
    # Local (llama3.2/qwen2.5/mistral) and the other cloud free models were
    # removed — unusable for agentic work here (no tool calls / too slow / N/A).
    {"id": "ollama_chat/gpt-oss:120b-cloud", "label": "GPT-OSS 120B (cloud)",
     "provider": "Ollama Cloud", "key_env": "OLLAMA_API_KEY", "local": False,
     "note": "free tier (signed in) — the only reliable free model"},
]

# Fast lookup id -> key_env (built once at import).
_KEY_ENV_BY_ID: dict[str, str | None] = {e["id"]: e["key_env"] for e in CATALOG}


def _stored_secret_names() -> set[str]:
    """Secret names known to the Keychain index (values never read)."""
    try:
        from jarvis.secrets import SecretStore

        return set(SecretStore().list_names())
    except Exception:
        return set()


def key_present(key_env: str | None) -> bool:
    """True if the credential for ``key_env`` is available.

    A ``None`` ``key_env`` means a local model (no key needed) -> always True.
    Otherwise the key counts as present if it is a non-empty value in
    ``os.environ`` (Jarvis loads Keychain secrets into env at startup) OR its
    name is in the stored secret-names index.
    """
    if key_env is None:
        return True
    if (os.environ.get(key_env) or "").strip():
        return True
    return key_env in _stored_secret_names()


def requires_key(model_id: str) -> str | None:
    """The env var a model id needs, or None if local / unknown.

    Unknown ids return None so callers treat them as not gated (the override
    file may carry ids outside the curated catalog)."""
    return _KEY_ENV_BY_ID.get(model_id)


def entries_with_status() -> list[dict]:
    """The catalog with a per-entry ``key_present`` bool added."""
    return [{**e, "key_present": key_present(e["key_env"])} for e in CATALOG]


def keys_status() -> dict[str, bool]:
    """Map of each distinct proprietary ``key_env`` -> present bool."""
    out: dict[str, bool] = {}
    for e in CATALOG:
        ke = e["key_env"]
        if ke is not None and ke not in out:
            out[ke] = key_present(ke)
    return out

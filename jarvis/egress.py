from __future__ import annotations

import os
import re
from urllib.parse import parse_qsl, urlsplit

# Default-deny: only these hosts (and their subdomains) may receive data.
DEFAULT_ALLOW: tuple[str, ...] = (
    "127.0.0.1",
    "localhost",
    "::1",
    "ollama.com",
    "api.anthropic.com",
    "api.openai.com",
    "openrouter.ai",
    "generativelanguage.googleapis.com",
    "api.telegram.org",
    "duckduckgo.com",
    "html.duckduckgo.com",
)

_SECRET_PARAMS = {"key", "token", "secret", "password", "api_key"}
_LONG_SECRET = re.compile(r"[A-Za-z0-9+/=_-]{24,}")
_HEX_SECRET = re.compile(r"[0-9a-fA-F]{24,}")


def _host_of(url_or_host: str) -> str:
    """Extract a lowercase, port-stripped host from a URL or bare host."""
    s = (url_or_host or "").strip()
    if not s:
        return ""
    parsed = urlsplit(s if "//" in s else "//" + s)
    host = parsed.hostname or ""
    return host.lower()


class EgressPolicy:
    def __init__(self, allow: list[str] | None = None) -> None:
        entries = list(DEFAULT_ALLOW)
        env = os.environ.get("JARVIS_EGRESS_ALLOW", "")
        entries += [e.strip().lower() for e in env.split(",") if e.strip()]
        entries += [e.strip().lower() for e in (allow or []) if e.strip()]
        self.allow: list[str] = entries

    def allowed(self, url_or_host: str) -> bool:
        host = _host_of(url_or_host)
        if not host:
            return False
        for entry in self.allow:
            if host == entry or host.endswith("." + entry):
                return True
        return False

    def check(self, url: str) -> str | None:
        if self.allowed(url):
            return None
        host = _host_of(url) or url
        return f"egress blocked: {host} not in allowlist"

    def contains_secret(self, url: str) -> bool:
        if "BEGIN PRIVATE KEY" in (url or ""):
            return True
        query = urlsplit(url if "//" in (url or "") else "//" + (url or "")).query
        for name, value in parse_qsl(query, keep_blank_values=True):
            if name.lower() in _SECRET_PARAMS:
                return True
            if len(value) >= 24 and (_HEX_SECRET.fullmatch(value) or _LONG_SECRET.fullmatch(value)):
                return True
        return False

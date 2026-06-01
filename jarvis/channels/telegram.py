from __future__ import annotations

import os
from typing import Callable

import httpx

from jarvis.channels.base import Channel

_API = "https://api.telegram.org/bot{token}/{method}"
_POLL_TIMEOUT = 30


def _parse_chat_ids(raw: str | None) -> set[int]:
    if not raw:
        return set()
    return {int(p) for p in raw.split(",") if p.strip()}


class TelegramChannel(Channel):
    """Inbound Telegram chat via long-polling getUpdates.

    Only chat_ids in the allowlist (if any) are served, so a leaked bot
    token does not let strangers drive the agent.
    """

    def __init__(
        self,
        token: str | None = None,
        allowed_chat_ids: set[int] | list[int] | None = None,
    ) -> None:
        self.token = token or os.environ.get("TELEGRAM_BOT_TOKEN")
        if allowed_chat_ids is None:
            self.allowed_chat_ids = _parse_chat_ids(
                os.environ.get("TELEGRAM_ALLOWED_CHAT_IDS")
            )
        else:
            self.allowed_chat_ids = set(allowed_chat_ids)

    def _url(self, method: str) -> str:
        return _API.format(token=self.token, method=method)

    def _send(self, chat_id: int, text: str) -> None:
        httpx.post(
            self._url("sendMessage"),
            json={"chat_id": chat_id, "text": text},
            timeout=_POLL_TIMEOUT + 10,
        )

    def _poll_once(self, offset: int, handler: Callable[[str], str]) -> int:
        """Fetch one batch of updates, dispatch them, return the next offset."""
        resp = httpx.get(
            self._url("getUpdates"),
            params={"offset": offset, "timeout": _POLL_TIMEOUT},
            timeout=_POLL_TIMEOUT + 10,
        )
        resp.raise_for_status()
        for update in resp.json().get("result", []):
            offset = update["update_id"] + 1
            message = update.get("message") or {}
            text = message.get("text")
            chat_id = (message.get("chat") or {}).get("id")
            if text is None or chat_id is None:
                continue
            if self.allowed_chat_ids and chat_id not in self.allowed_chat_ids:
                continue
            self._send(chat_id, handler(text))
        return offset

    def run(self, handler: Callable[[str], str]) -> None:
        if not self.token:
            raise RuntimeError(
                "No Telegram bot token: pass token= or set TELEGRAM_BOT_TOKEN."
            )
        offset = 0
        while True:
            try:
                offset = self._poll_once(offset, handler)
            except Exception:
                continue

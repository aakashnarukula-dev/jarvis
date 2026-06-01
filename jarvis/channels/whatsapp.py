from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Callable

from jarvis.channels.base import Channel

_WEB_URL = "https://web.whatsapp.com"
_DEFAULT_PROFILE = Path(os.path.expanduser("~/.jarvis/whatsapp"))
_POLL_INTERVAL = 5


def _parse_contacts(raw: str | None) -> set[str]:
    if not raw:
        return set()
    return {p.strip() for p in raw.split(",") if p.strip()}


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


class WhatsAppChannel(Channel):
    """Inbound WhatsApp via WhatsApp Web automation (unofficial, fragile).

    WhatsApp has no official personal API. This drives web.whatsapp.com with
    Playwright using a PERSISTENT logged-in profile (scan the QR once). Replies
    are sent FROM the user's own account, so it is strictly allowlist-gated and
    defaults to draft-only (``auto_send=False``).
    """

    def __init__(
        self,
        allowed_contacts: set[str] | list[str] | None = None,
        auto_send: bool | None = None,
        profile_dir: str | Path | None = None,
    ) -> None:
        if allowed_contacts is None:
            self.allowed_contacts = _parse_contacts(
                os.environ.get("WHATSAPP_ALLOWED_CONTACTS")
            )
            if not self.allowed_contacts:
                # fall back to the dashboard-managed contact list
                try:
                    from jarvis.contacts import ContactStore
                    self.allowed_contacts = {c["name"] for c in ContactStore().allowed()}
                except Exception:
                    pass
        else:
            self.allowed_contacts = set(allowed_contacts)
        if auto_send is None:
            self.auto_send = _env_flag("WHATSAPP_AUTO_SEND")
        else:
            self.auto_send = auto_send
        self.profile_dir = Path(profile_dir) if profile_dir else _DEFAULT_PROFILE

    def _handle_message(
        self,
        contact: str,
        text: str,
        handler: Callable[[str], str],
        send_fn: Callable[[str], None],
    ) -> str | None:
        """Core per-message logic, independent of the browser.

        Returns None (ignored) if ``contact`` is not allowlisted. Otherwise
        computes ``reply = handler(text)``, sends it via ``send_fn`` when
        ``auto_send`` is set, and returns the reply for review/logging.
        """
        if self.allowed_contacts and contact not in self.allowed_contacts:
            return None
        reply = handler(text)
        if self.auto_send:
            send_fn(reply)
        return reply

    def run(self, handler: Callable[[str], str]) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise RuntimeError(
                "install playwright + run 'playwright install chromium' "
                "for the WhatsApp channel"
            ) from exc

        self.profile_dir.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as pw:
            ctx = pw.chromium.launch_persistent_context(
                str(self.profile_dir), headless=False
            )
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(_WEB_URL)
            try:
                while True:
                    try:
                        self._poll_once(page, handler)
                    except Exception:
                        pass
                    time.sleep(_POLL_INTERVAL)
            finally:
                ctx.close()

    def _poll_once(self, page, handler: Callable[[str], str]) -> None:
        """Scan unread chats once and dispatch new inbound messages."""
        for chat in page.query_selector_all("[aria-label='Unread']"):
            contact = (chat.get_attribute("title") or "").strip()
            if self.allowed_contacts and contact not in self.allowed_contacts:
                continue
            chat.click()
            page.wait_for_selector("[data-testid='conversation-panel-messages']")
            text = self._latest_inbound_text(page)
            if not text:
                continue

            def send_fn(reply: str) -> None:
                box = page.query_selector("[data-testid='conversation-compose-box-input']")
                box.click()
                box.type(reply)
                page.keyboard.press("Enter")

            reply = self._handle_message(contact, text, handler, send_fn)
            if reply is not None and not self.auto_send:
                print(f"[whatsapp draft -> {contact}] {reply}")

    @staticmethod
    def _latest_inbound_text(page) -> str | None:
        nodes = page.query_selector_all("[data-testid='msg-container']")
        if not nodes:
            return None
        last = nodes[-1]
        span = last.query_selector("span.selectable-text")
        return span.inner_text().strip() if span else None

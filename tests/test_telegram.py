from __future__ import annotations

import pytest

from jarvis.channels import telegram
from jarvis.channels.telegram import TelegramChannel


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self._payload


def _updates(chat_id: int, text: str, update_id: int = 100) -> dict:
    return {
        "result": [
            {
                "update_id": update_id,
                "message": {"chat": {"id": chat_id}, "text": text},
            }
        ]
    }


@pytest.fixture
def captured(monkeypatch):
    """Patch httpx.get to a canned getUpdates and capture sendMessage POSTs."""
    sent: list[dict] = []
    state = {"updates": _updates(42, "hello")}

    def fake_get(url, *args, **kwargs):
        return _FakeResponse(state["updates"])

    def fake_post(url, *args, **kwargs):
        sent.append(kwargs.get("json", {}))
        return _FakeResponse({})

    monkeypatch.setattr(telegram.httpx, "get", fake_get)
    monkeypatch.setattr(telegram.httpx, "post", fake_post)
    return sent, state


def test_no_token_raises(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    ch = TelegramChannel(token=None)
    with pytest.raises(RuntimeError):
        ch.run(lambda text: text)


def test_poll_once_calls_handler_and_replies(captured):
    sent, _ = captured
    ch = TelegramChannel(token="t")
    calls: list[str] = []

    def handler(text: str) -> str:
        calls.append(text)
        return f"reply: {text}"

    new_offset = ch._poll_once(0, handler)

    assert calls == ["hello"]
    assert new_offset == 101
    assert sent == [{"chat_id": 42, "text": "reply: hello"}]


def test_allowlist_blocks_other_chat(captured):
    sent, state = captured
    state["updates"] = _updates(999, "intruder")
    ch = TelegramChannel(token="t", allowed_chat_ids={42})
    calls: list[str] = []

    new_offset = ch._poll_once(0, lambda text: calls.append(text) or "x")

    assert calls == []          # handler never invoked
    assert sent == []           # nothing sent back
    assert new_offset == 101    # offset still advances past the update


def test_allowlist_allows_listed_chat(captured):
    sent, _ = captured
    ch = TelegramChannel(token="t", allowed_chat_ids={42})
    ch._poll_once(0, lambda text: "ok")
    assert sent == [{"chat_id": 42, "text": "ok"}]


def test_allowlist_from_env(monkeypatch):
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "1, 2 ,3")
    ch = TelegramChannel(token="t")
    assert ch.allowed_chat_ids == {1, 2, 3}

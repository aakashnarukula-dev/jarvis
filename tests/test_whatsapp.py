from __future__ import annotations

from jarvis.channels.whatsapp import WhatsAppChannel, _parse_contacts


def _fixture(**kwargs):
    calls: list[str] = []
    sent: list[str] = []
    handler = lambda text: calls.append(text) or f"reply: {text}"
    send_fn = lambda reply: sent.append(reply)
    return WhatsAppChannel(**kwargs), calls, sent, handler, send_fn


def test_allowlisted_contact_calls_handler_and_returns_reply():
    ch, calls, sent, handler, send_fn = _fixture(allowed_contacts={"Amma"})
    reply = ch._handle_message("Amma", "ela unnav", handler, send_fn)
    assert calls == ["ela unnav"]
    assert reply == "reply: ela unnav"


def test_auto_send_true_invokes_send_fn():
    ch, calls, sent, handler, send_fn = _fixture(
        allowed_contacts={"Amma"}, auto_send=True
    )
    reply = ch._handle_message("Amma", "hi", handler, send_fn)
    assert sent == ["reply: hi"]
    assert reply == "reply: hi"


def test_non_allowlisted_contact_ignored():
    ch, calls, sent, handler, send_fn = _fixture(allowed_contacts={"Amma"})
    reply = ch._handle_message("Stranger", "hi", handler, send_fn)
    assert reply is None
    assert calls == []
    assert sent == []


def test_auto_send_false_returns_reply_without_sending():
    ch, calls, sent, handler, send_fn = _fixture(
        allowed_contacts={"Amma"}, auto_send=False
    )
    reply = ch._handle_message("Amma", "hi", handler, send_fn)
    assert reply == "reply: hi"
    assert calls == ["hi"]
    assert sent == []


def test_allowlist_from_env(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ALLOWED_CONTACTS", "Amma, Nanna ,+919999999999")
    ch = WhatsAppChannel()
    assert ch.allowed_contacts == {"Amma", "Nanna", "+919999999999"}


def test_auto_send_from_env(monkeypatch):
    monkeypatch.setenv("WHATSAPP_AUTO_SEND", "true")
    ch = WhatsAppChannel(allowed_contacts={"Amma"})
    assert ch.auto_send is True


def test_parse_contacts_empty():
    assert _parse_contacts(None) == set()
    assert _parse_contacts("") == set()

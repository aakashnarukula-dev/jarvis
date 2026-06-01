from __future__ import annotations

import json

import pytest

from jarvis import contacts
from jarvis.contacts import ContactStore, google_contacts


@pytest.fixture
def store_path(tmp_path):
    return tmp_path / "contacts.json"


def test_add_and_allowed(store_path):
    s = ContactStore(store_path)
    s.add("Alice", "+15550001")
    s.add("Bob")
    allowed = s.allowed()
    assert allowed == [
        {"name": "Alice", "phone": "+15550001"},
        {"name": "Bob", "phone": None},
    ]


def test_add_dedupes_case_insensitively_and_updates_phone(store_path):
    s = ContactStore(store_path)
    s.add("Alice", "+1")
    s.add("ALICE", "+2")
    assert s.allowed() == [{"name": "Alice", "phone": "+2"}]
    # Re-adding without a phone keeps the existing one.
    s.add("alice")
    assert s.allowed() == [{"name": "Alice", "phone": "+2"}]


def test_remove_case_insensitive(store_path):
    s = ContactStore(store_path)
    s.add("Alice")
    s.add("Bob")
    s.remove("ALICE")
    assert [e["name"] for e in s.allowed()] == ["Bob"]
    s.remove("missing")  # no-op
    assert [e["name"] for e in s.allowed()] == ["Bob"]


def test_is_allowed_exact_and_case_insensitive(store_path):
    s = ContactStore(store_path)
    s.add("Charlie")
    assert s.is_allowed("charlie") is True
    assert s.is_allowed("CHARLIE") is True
    assert s.is_allowed("Dave") is False


def test_is_allowed_fuzzy_substring_both_directions(store_path):
    s = ContactStore(store_path)
    s.add("Mom")
    # Stored name contained by the WhatsApp display name.
    assert s.is_allowed("Mom ❤️") is True
    s.add("Jonathan Smith")
    # WhatsApp display name contained by the stored name.
    assert s.is_allowed("Jonathan") is True


def test_is_allowed_empty_query(store_path):
    s = ContactStore(store_path)
    s.add("Alice")
    assert s.is_allowed("") is False
    assert s.is_allowed("   ") is False


def test_persistence_reload_from_path(store_path):
    s = ContactStore(store_path)
    s.add("Alice", "+15550001")
    s.add("Bob")
    # A fresh store over the same path sees the persisted data.
    reloaded = ContactStore(store_path)
    assert reloaded.allowed() == [
        {"name": "Alice", "phone": "+15550001"},
        {"name": "Bob", "phone": None},
    ]


def test_atomic_write_leaves_no_tmp(store_path):
    s = ContactStore(store_path)
    s.add("Alice")
    leftovers = list(store_path.parent.glob("*.tmp"))
    assert leftovers == []


def test_corrupt_file_tolerated(store_path):
    store_path.write_text("{ this is not json")
    s = ContactStore(store_path)
    assert s.allowed() == []
    # Still usable after recovering from corruption.
    s.add("Alice")
    assert s.allowed() == [{"name": "Alice", "phone": None}]


def test_missing_file_tolerated(store_path):
    s = ContactStore(store_path)
    assert s.allowed() == []


def test_wrong_shape_tolerated(store_path):
    store_path.write_text(json.dumps({"whatsapp_allow": "not-a-list"}))
    assert ContactStore(store_path).allowed() == []
    store_path.write_text(json.dumps(["not", "a", "dict"]))
    assert ContactStore(store_path).allowed() == []


# --- google_contacts -------------------------------------------------------


def test_google_contacts_empty_when_libs_absent(monkeypatch):
    """If the lazy import of _service fails (libs absent), return [] not raise."""

    def _boom(*_a, **_k):
        raise ImportError("No module named 'googleapiclient'")

    monkeypatch.setattr(contacts, "_service", _boom, raising=False)
    # Also patch the real source so the in-function import picks up the failure.
    import jarvis.tools.google as gmod

    monkeypatch.setattr(gmod, "_service", _boom)
    assert google_contacts() == []


def test_google_contacts_empty_when_no_creds(monkeypatch):
    import jarvis.tools.google as gmod

    def _no_creds(*_a, **_k):
        raise FileNotFoundError("no creds")

    monkeypatch.setattr(gmod, "_service", _no_creds)
    assert google_contacts() == []


class _FakeConnections:
    def __init__(self, pages):
        self._pages = pages
        self._calls = 0

    def list(self, **kwargs):
        self._kwargs = kwargs
        return self

    def execute(self):
        page = self._pages[self._calls]
        self._calls += 1
        return page


class _FakePeople:
    def __init__(self, pages):
        self._conns = _FakeConnections(pages)

    def connections(self):
        return self._conns


class _FakeService:
    def __init__(self, pages):
        self._people = _FakePeople(pages)

    def people(self):
        return self._people


_FAKE_RESPONSE = {
    "connections": [
        {
            "names": [{"displayName": "Alice Example"}],
            "phoneNumbers": [{"value": "+15550001"}, {"value": "+15550002"}],
            "emailAddresses": [{"value": "alice@example.com"}],
        },
        {
            "names": [{"displayName": "Bob Builder"}],
            # No phone, no email.
        },
    ]
}


def test_google_contacts_parses_fake_response(monkeypatch):
    import jarvis.tools.google as gmod

    monkeypatch.setattr(gmod, "_service", lambda *a, **k: _FakeService([_FAKE_RESPONSE]))
    out = google_contacts()
    assert out == [
        {"name": "Alice Example", "phone": "+15550001", "email": "alice@example.com"},
        {"name": "Bob Builder", "phone": None, "email": None},
    ]


def test_google_contacts_query_filters_by_name(monkeypatch):
    import jarvis.tools.google as gmod

    monkeypatch.setattr(gmod, "_service", lambda *a, **k: _FakeService([_FAKE_RESPONSE]))
    out = google_contacts(query="alice")
    assert [c["name"] for c in out] == ["Alice Example"]


def test_google_contacts_respects_limit(monkeypatch):
    import jarvis.tools.google as gmod

    monkeypatch.setattr(gmod, "_service", lambda *a, **k: _FakeService([_FAKE_RESPONSE]))
    out = google_contacts(limit=1)
    assert len(out) == 1
    assert out[0]["name"] == "Alice Example"

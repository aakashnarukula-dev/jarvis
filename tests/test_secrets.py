from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest

from jarvis import secrets as secrets_mod
from jarvis.secrets import SecretStore


@pytest.fixture
def fake_keyring(monkeypatch):
    store: dict[tuple[str, str], str] = {}

    def set_password(service, name, value):
        store[(service, name)] = value

    def get_password(service, name):
        return store.get((service, name))

    def delete_password(service, name):
        store.pop((service, name), None)

    fake = SimpleNamespace(
        set_password=set_password,
        get_password=get_password,
        delete_password=delete_password,
    )
    monkeypatch.setitem(sys.modules, "keyring", fake)
    return fake


@pytest.fixture
def index_path(tmp_path, monkeypatch):
    path = tmp_path / "secret_names.json"
    monkeypatch.setattr(secrets_mod.config, "HOME", tmp_path)
    return path


@pytest.fixture
def store(fake_keyring, index_path):
    return SecretStore(index_path=index_path)


def test_set_get_roundtrip(store):
    store.set("API_KEY", "s3cret")
    assert store.get("API_KEY") == "s3cret"


def test_delete_removes_value_and_name(store):
    store.set("API_KEY", "s3cret")
    store.delete("API_KEY")
    assert store.get("API_KEY", fallback_env=False) is None
    assert store.has("API_KEY") is False


def test_delete_missing_is_tolerated(store):
    store.delete("NOPE")  # must not raise


def test_has(store):
    assert store.has("API_KEY") is False
    store.set("API_KEY", "v")
    assert store.has("API_KEY") is True


def test_list_names_returns_names_not_values(store):
    store.set("API_KEY", "s3cret")
    store.set("DB_PASS", "hunter2")
    names = store.list_names()
    assert sorted(names) == ["API_KEY", "DB_PASS"]
    assert "s3cret" not in names
    assert "hunter2" not in names


def test_get_falls_back_to_environ(store, monkeypatch):
    monkeypatch.setenv("ENV_ONLY", "from-env")
    assert store.get("ENV_ONLY") == "from-env"
    assert store.get("ENV_ONLY", fallback_env=False) is None


def test_index_file_contains_names_not_values(store, index_path):
    store.set("API_KEY", "s3cret")
    raw = index_path.read_text()
    assert "API_KEY" in raw
    assert "s3cret" not in raw
    assert json.loads(raw) == ["API_KEY"]


def test_load_into_env_injects_only_missing(store, monkeypatch):
    store.set("NEW_SECRET", "newval")
    store.set("EXISTING", "stored")
    monkeypatch.setenv("EXISTING", "preset")
    monkeypatch.delenv("NEW_SECRET", raising=False)

    count = secrets_mod.load_into_env()

    import os

    assert count == 1
    assert os.environ["NEW_SECRET"] == "newval"
    assert os.environ["EXISTING"] == "preset"


def test_secret_helper_uses_default(store, monkeypatch):
    monkeypatch.delenv("MISSING", raising=False)
    assert secrets_mod.secret("MISSING", "fallback") == "fallback"
    store.set("PRESENT", "real")
    assert secrets_mod.secret("PRESENT") == "real"

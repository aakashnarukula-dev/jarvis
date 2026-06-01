from __future__ import annotations

import json
import os
from pathlib import Path

from jarvis import config

SERVICE = "jarvis"


class SecretStore:
    """Secure secret store backed by the macOS Keychain (encrypted at rest).

    Secret values live only in the Keychain. A names-only index is kept on disk
    so we can enumerate / bulk-load secrets without ever persisting their values.
    """

    SERVICE = SERVICE

    def __init__(self, index_path: Path | None = None) -> None:
        self._index_path = Path(index_path) if index_path else config.HOME / "secret_names.json"

    def _load_index(self) -> list[str]:
        try:
            data = json.loads(self._index_path.read_text())
        except (FileNotFoundError, ValueError, OSError):
            return []
        return [str(n) for n in data] if isinstance(data, list) else []

    def _save_index(self, names: list[str]) -> None:
        ordered = sorted(set(names))
        self._index_path.parent.mkdir(parents=True, exist_ok=True)
        self._index_path.write_text(json.dumps(ordered, indent=2))

    def _add_name(self, name: str) -> None:
        names = self._load_index()
        if name not in names:
            names.append(name)
            self._save_index(names)

    def _drop_name(self, name: str) -> None:
        names = self._load_index()
        if name in names:
            names.remove(name)
            self._save_index(names)

    def set(self, name: str, value: str) -> None:
        try:
            import keyring
        except ImportError as exc:
            raise RuntimeError(
                "keyring is required to store secrets; install with `pip install 'jarvis[secrets]'`"
            ) from exc
        try:
            keyring.set_password(self.SERVICE, name, value)
        except Exception as exc:
            raise RuntimeError(f"keyring is unavailable: {exc}") from exc
        self._add_name(name)

    def get(self, name: str, fallback_env: bool = True) -> str | None:
        value = None
        try:
            import keyring

            value = keyring.get_password(self.SERVICE, name)
        except Exception:
            value = None
        if value is None and fallback_env:
            return os.environ.get(name)
        return value

    def delete(self, name: str) -> None:
        try:
            import keyring

            keyring.delete_password(self.SERVICE, name)
        except Exception:
            pass
        self._drop_name(name)

    def has(self, name: str) -> bool:
        return name in self._load_index()

    def list_names(self) -> list[str]:
        return self._load_index()


def secret(name: str, default: str | None = None) -> str | None:
    return SecretStore().get(name) or default


def load_into_env() -> int:
    store = SecretStore()
    loaded = 0
    for name in store.list_names():
        if name in os.environ:
            continue
        try:
            value = store.get(name, fallback_env=False)
        except Exception:
            value = None
        if value is not None:
            os.environ[name] = value
            loaded += 1
    return loaded

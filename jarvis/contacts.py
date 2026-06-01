from __future__ import annotations

import json
import os
from pathlib import Path

from jarvis import config

# Managed contact list for the agent: the WhatsApp friends allowlist plus a
# read-only fetch of the user's Google Contacts. The store is a small JSON file
# the UI edits; google_contacts() is an optional convenience for populating it.

_CONTACTS_FILE = config.HOME / "contacts.json"


class ContactStore:
    """JSON-backed allowlist of contacts the agent may message on WhatsApp.

    Shape on disk: ``{"whatsapp_allow": [{"name": str, "phone": str|None}, ...]}``.
    Missing or corrupt files are tolerated and treated as an empty allowlist.
    Every mutation is persisted with an atomic write.
    """

    def __init__(self, path: str | os.PathLike | None = None) -> None:
        self.path = Path(path) if path is not None else _CONTACTS_FILE
        self._allow: list[dict] = self._load()

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text())
        except (FileNotFoundError, ValueError, OSError):
            return []
        if not isinstance(data, dict):
            return []
        entries = data.get("whatsapp_allow")
        if not isinstance(entries, list):
            return []
        cleaned: list[dict] = []
        for e in entries:
            if isinstance(e, dict) and isinstance(e.get("name"), str):
                cleaned.append({"name": e["name"], "phone": e.get("phone")})
        return cleaned

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps({"whatsapp_allow": self._allow}, indent=2))
        os.replace(tmp, self.path)

    def allowed(self) -> list[dict]:
        """Return a copy of the current allowlist."""
        return [dict(e) for e in self._allow]

    def add(self, name: str, phone: str | None = None) -> None:
        """Add a contact, deduping by case-insensitive name.

        Re-adding an existing name updates its phone number instead of
        creating a duplicate entry.
        """
        key = name.casefold()
        for e in self._allow:
            if e["name"].casefold() == key:
                if phone is not None:
                    e["phone"] = phone
                self._save()
                return
        self._allow.append({"name": name, "phone": phone})
        self._save()

    def remove(self, name: str) -> None:
        """Remove a contact by case-insensitive name (no-op if absent)."""
        key = name.casefold()
        before = len(self._allow)
        self._allow = [e for e in self._allow if e["name"].casefold() != key]
        if len(self._allow) != before:
            self._save()

    def is_allowed(self, name: str) -> bool:
        """Case-insensitive membership with fuzzy substring matching.

        WhatsApp display names vary (e.g. "Mom ❤️" vs stored "Mom"), so a match
        also succeeds when either name contains the other.
        """
        q = name.casefold().strip()
        if not q:
            return False
        for e in self._allow:
            n = e["name"].casefold().strip()
            if not n:
                continue
            if q == n or q in n or n in q:
                return True
        return False


def google_contacts(query: str | None = None, limit: int = 200) -> list[dict]:
    """Fetch the user's Google Contacts via the People API.

    Returns ``[{"name", "phone", "email"}]`` (the first of each field per
    contact). Reuses the lazy-import + creds-loading pattern from
    ``jarvis.tools.google._service``. If the google libs or OAuth creds are
    absent this returns ``[]`` rather than raising, so the UI can fall back to
    manual add.

    Requires the ``https://www.googleapis.com/auth/contacts.readonly`` OAuth
    scope to be granted on the stored credentials.
    """
    try:
        from jarvis.tools.google import _service

        svc = _service("people", "v1")
    except Exception:
        return []

    results: list[dict] = []
    page_token: str | None = None
    try:
        while len(results) < limit:
            resp = (
                svc.people()
                .connections()
                .list(
                    resourceName="people/me",
                    personFields="names,phoneNumbers,emailAddresses",
                    pageSize=min(limit - len(results), 1000),
                    pageToken=page_token,
                )
                .execute()
            )
            for person in resp.get("connections", []):
                results.append(_parse_person(person))
                if len(results) >= limit:
                    break
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
    except Exception:
        return results

    if query:
        q = query.casefold()
        results = [c for c in results if q in (c["name"] or "").casefold()]
    return results[:limit]


def _parse_person(person: dict) -> dict:
    names = person.get("names") or []
    phones = person.get("phoneNumbers") or []
    emails = person.get("emailAddresses") or []
    return {
        "name": names[0].get("displayName") if names else None,
        "phone": phones[0].get("value") if phones else None,
        "email": emails[0].get("value") if emails else None,
    }

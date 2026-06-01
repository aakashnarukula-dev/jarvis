from __future__ import annotations

import base64

import pytest

from jarvis.tools import deeplink as deeplink_mod
from jarvis.tools import image_gen as image_gen_mod
from jarvis.tools.deeplink import (
    CalendarDeeplinkTool,
    FlightsDeeplinkTool,
    MapsDeeplinkTool,
)
from jarvis.tools.image_gen import ImageGenTool
from jarvis.tools.speak import SpeakTool
from jarvis.types import Risk


class _OpenCapture:
    """Records argv passed to subprocess.run and returns success."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, argv, *args, **kwargs):
        self.calls.append(argv)
        return None

    @property
    def last(self) -> list[str]:
        return self.calls[-1]


# ---- speak -----------------------------------------------------------------

def test_speak_calls_tts(monkeypatch):
    spoken: list[str] = []
    monkeypatch.setattr(
        "jarvis.tools.speak.TTS.speak",
        lambda self, text: spoken.append(text) or True,
    )
    res = SpeakTool().run({"text": "hello there"})
    assert res.ok
    assert spoken == ["hello there"]


def test_speak_reports_failure(monkeypatch):
    monkeypatch.setattr("jarvis.tools.speak.TTS.speak", lambda self, text: False)
    res = SpeakTool().run({"text": "x"})
    assert res.ok is False
    assert "tts" in (res.error or "")


def test_speak_risk_auto():
    assert SpeakTool().risk({"text": "x"}) is Risk.AUTO


# ---- deeplinks -------------------------------------------------------------

def test_flights_url(monkeypatch):
    cap = _OpenCapture()
    monkeypatch.setattr(deeplink_mod.subprocess, "run", cap)
    res = FlightsDeeplinkTool().run(
        {"origin": "San Francisco", "destination": "New York", "date": "2026-07-04"}
    )
    assert res.ok
    url = res.output
    assert url.startswith("https://www.google.com/travel/flights?q=")
    assert "San+Francisco" in url
    assert "New+York" in url
    assert "2026-07-04" in url
    assert cap.last == ["open", url]


def test_flights_url_without_date(monkeypatch):
    cap = _OpenCapture()
    monkeypatch.setattr(deeplink_mod.subprocess, "run", cap)
    res = FlightsDeeplinkTool().run({"origin": "LAX", "destination": "JFK"})
    assert res.ok
    assert "on" not in res.output.lower().split("?q=")[1]
    assert cap.last == ["open", res.output]


def test_maps_url(monkeypatch):
    cap = _OpenCapture()
    monkeypatch.setattr(deeplink_mod.subprocess, "run", cap)
    res = MapsDeeplinkTool().run(
        {"destination": "Golden Gate Bridge", "origin": "Palo Alto"}
    )
    assert res.ok
    url = res.output
    assert url.startswith("https://www.google.com/maps?")
    assert "saddr=Palo+Alto" in url
    assert "daddr=Golden+Gate+Bridge" in url
    assert cap.last == ["open", url]


def test_maps_url_without_origin(monkeypatch):
    cap = _OpenCapture()
    monkeypatch.setattr(deeplink_mod.subprocess, "run", cap)
    res = MapsDeeplinkTool().run({"destination": "Tahoe"})
    assert res.ok
    assert "saddr=&daddr=Tahoe" in res.output


def test_calendar_url(monkeypatch):
    cap = _OpenCapture()
    monkeypatch.setattr(deeplink_mod.subprocess, "run", cap)
    res = CalendarDeeplinkTool().run(
        {"title": "Team Sync", "start": "20260704T130000Z", "end": "20260704T140000Z"}
    )
    assert res.ok
    url = res.output
    assert url.startswith("https://calendar.google.com/calendar/render?")
    assert "action=TEMPLATE" in url
    assert "text=Team+Sync" in url
    assert "dates=20260704T130000Z%2F20260704T140000Z" in url
    assert cap.last == ["open", url]


def test_calendar_url_defaults_end_to_start(monkeypatch):
    cap = _OpenCapture()
    monkeypatch.setattr(deeplink_mod.subprocess, "run", cap)
    res = CalendarDeeplinkTool().run({"title": "Solo", "start": "20260704T130000Z"})
    assert res.ok
    assert "dates=20260704T130000Z%2F20260704T130000Z" in res.output


def test_deeplinks_risk_auto():
    assert FlightsDeeplinkTool().risk({"origin": "a", "destination": "b"}) is Risk.AUTO
    assert MapsDeeplinkTool().risk({"destination": "b"}) is Risk.AUTO
    assert CalendarDeeplinkTool().risk({"title": "t", "start": "s"}) is Risk.AUTO


# ---- image_gen -------------------------------------------------------------

class _FakeResponse:
    def __init__(self, payload=None, content=b"") -> None:
        self._payload = payload
        self.content = content

    def raise_for_status(self) -> None:
        pass

    def json(self):
        return self._payload


class _FakeClient:
    def __init__(self, post_payload=None, get_content=b"") -> None:
        self._post_payload = post_payload
        self._get_content = get_content
        self.posts: list[dict] = []

    def __enter__(self) -> "_FakeClient":
        return self

    def __exit__(self, *exc) -> None:
        pass

    def post(self, url, **kwargs):
        self.posts.append({"url": url, **kwargs})
        return _FakeResponse(payload=self._post_payload)

    def get(self, url, **kwargs):
        return _FakeResponse(content=self._get_content)


def test_image_gen_no_backend(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("FAL_KEY", raising=False)
    res = ImageGenTool().run({"prompt": "a cat"})
    assert res.ok is False
    assert res.error == "no image backend configured: set OPENAI_API_KEY or FAL_KEY"


def test_image_gen_openai_writes_png(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("FAL_KEY", raising=False)
    png = b"\x89PNG\r\n\x1a\nfake"
    payload = {"data": [{"b64_json": base64.b64encode(png).decode()}]}
    fake = _FakeClient(post_payload=payload)
    monkeypatch.setattr(image_gen_mod.httpx, "Client", lambda *a, **k: fake)

    out = tmp_path / "img.png"
    res = ImageGenTool().run({"prompt": "a cat", "out": str(out)})
    assert res.ok
    assert res.output == str(out)
    assert out.read_bytes() == png
    assert fake.posts[0]["url"] == "https://api.openai.com/v1/images/generations"
    assert fake.posts[0]["headers"]["Authorization"] == "Bearer sk-test"


def test_image_gen_fal_writes_png(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("FAL_KEY", "fal-test")
    png = b"fal-bytes"
    payload = {"images": [{"url": "https://fal.media/out.png"}]}
    fake = _FakeClient(post_payload=payload, get_content=png)
    monkeypatch.setattr(image_gen_mod.httpx, "Client", lambda *a, **k: fake)

    out = tmp_path / "fal.png"
    res = ImageGenTool().run({"prompt": "a dog", "out": str(out)})
    assert res.ok
    assert out.read_bytes() == png
    assert fake.posts[0]["url"] == "https://fal.run/fal-ai/flux/schnell"
    assert fake.posts[0]["headers"]["Authorization"] == "Key fal-test"


def test_image_gen_default_path(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.delenv("FAL_KEY", raising=False)
    png = b"bytes"
    payload = {"data": [{"b64_json": base64.b64encode(png).decode()}]}
    monkeypatch.setattr(
        image_gen_mod.httpx, "Client", lambda *a, **k: _FakeClient(post_payload=payload)
    )
    target = tmp_path / "default.png"
    monkeypatch.setattr(image_gen_mod, "_default_path", lambda: target)

    res = ImageGenTool().run({"prompt": "x"})
    assert res.ok
    assert res.output == str(target)
    assert target.exists()


def test_image_gen_network_error(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    def boom(*a, **k):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(image_gen_mod.httpx, "Client", boom)
    res = ImageGenTool().run({"prompt": "x", "out": "/tmp/none.png"})
    assert res.ok is False
    assert "connection refused" in (res.error or "")


def test_image_gen_risk_ask():
    assert ImageGenTool().risk({"prompt": "x"}) is Risk.ASK

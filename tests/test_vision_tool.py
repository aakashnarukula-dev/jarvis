from __future__ import annotations

from types import SimpleNamespace

import pytest

from jarvis.tools import vision_tool
from jarvis.tools.vision_tool import SeeTool
from jarvis.types import Risk


def _fake_resp(text: str):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))]
    )


@pytest.fixture
def patched(monkeypatch):
    """Stub screencapture (writing a real file) and litellm.completion."""
    calls = {"screencapture": 0, "completion": []}

    def fake_run(cmd, *a, **k):
        calls["screencapture"] += 1
        # cmd == ["screencapture", "-x", <path>]; create the file so it can be read.
        with open(cmd[-1], "wb") as f:
            f.write(b"\x89PNG\r\n")
        return SimpleNamespace(returncode=0)

    def fake_completion(*a, **k):
        calls["completion"].append(k)
        return _fake_resp("a terminal window")

    monkeypatch.setattr(vision_tool.subprocess, "run", fake_run)
    monkeypatch.setattr(vision_tool.litellm, "completion", fake_completion)
    return calls


def test_risk_is_auto():
    assert SeeTool().risk({}) is Risk.AUTO


def test_see_no_path_captures_screen(patched):
    res = SeeTool().run({"prompt": "what is here?"})
    assert res.ok
    assert res.output == "a terminal window"
    assert patched["screencapture"] == 1
    # image was sent as a data URL
    content = patched["completion"][0]["messages"][0]["content"]
    assert content[0]["text"] == "what is here?"
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_see_default_prompt(patched):
    SeeTool().run({})
    content = patched["completion"][0]["messages"][0]["content"]
    assert content[0]["text"] == "Describe what is on screen."


def test_see_with_path_skips_screencapture(patched, tmp_path):
    img = tmp_path / "shot.png"
    img.write_bytes(b"\x89PNG\r\n")
    res = SeeTool().run({"path": str(img)})
    assert res.ok
    assert res.output == "a terminal window"
    assert patched["screencapture"] == 0


def test_litellm_error_returns_not_ok(patched, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("model is not vision-capable")

    monkeypatch.setattr(vision_tool.litellm, "completion", boom)
    res = SeeTool().run({})
    assert res.ok is False
    assert "not vision-capable" in (res.error or "")

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

import pytest

from jarvis import config as config_mod
from jarvis.voice import hud as hud_mod
from jarvis.voice import tts as tts_mod
from jarvis.voice.daemon import VoiceDaemon
from jarvis.voice.hud import (
    HUD,
    HUDState,
    live_overlay_html_path,
    overlay_html_path,
)
from jarvis.voice.stt import STT
from jarvis.voice.tts import TTS


@dataclass
class FakeProc:
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""

    def wait(self) -> int:  # TTS now uses Popen(...).wait()
        return self.returncode

    def poll(self):
        return self.returncode


class Capture:
    """Records calls to subprocess.run and returns a canned FakeProc."""

    def __init__(self, proc: FakeProc | None = None):
        self.calls: list[dict] = []
        self.proc = proc or FakeProc()

    def __call__(self, argv, *args, **kwargs):
        self.calls.append({"argv": argv, "args": args, "kwargs": kwargs})
        return self.proc

    @property
    def last(self) -> dict:
        return self.calls[-1]


# ---- TTS -------------------------------------------------------------------

def test_tts_builds_say_argv_with_text(monkeypatch):
    cap = Capture()
    monkeypatch.setattr(tts_mod.subprocess, "Popen", cap)
    assert TTS().speak("hello world") is True
    assert cap.last["argv"] == ["say", "hello world"]


def test_tts_includes_voice_flag(monkeypatch):
    cap = Capture()
    monkeypatch.setattr(tts_mod.subprocess, "Popen", cap)
    assert TTS().speak("hi", voice="Samantha") is True
    assert cap.last["argv"] == ["say", "-v", "Samantha", "hi"]


def test_tts_empty_text_does_not_run(monkeypatch):
    cap = Capture()
    monkeypatch.setattr(tts_mod.subprocess, "run", cap)
    assert TTS().speak("   ") is False
    assert cap.calls == []


def test_tts_nonzero_return_is_false(monkeypatch):
    cap = Capture(FakeProc(returncode=1, stderr="boom"))
    monkeypatch.setattr(tts_mod.subprocess, "Popen", cap)
    assert TTS().speak("hi") is False


def test_tts_exception_is_false(monkeypatch):
    def boom(*a, **k):
        raise OSError("no say")

    monkeypatch.setattr(tts_mod.subprocess, "Popen", boom)
    assert TTS().speak("hi") is False


def test_tts_available(monkeypatch):
    monkeypatch.setattr(tts_mod.shutil, "which", lambda _: "/usr/bin/say")
    assert TTS().available() is True
    monkeypatch.setattr(tts_mod.shutil, "which", lambda _: None)
    assert TTS().available() is False


# ---- STT (mlx-whisper) -----------------------------------------------------

def test_stt_transcribe_raises_when_unavailable(monkeypatch):
    stt = STT()
    monkeypatch.setattr(stt, "available", lambda: False)
    with pytest.raises(RuntimeError, match="mlx-whisper"):
        stt.transcribe("/tmp/x.wav")


def test_stt_available_reflects_mlx_whisper(monkeypatch):
    from jarvis.voice import stt as stt_mod
    monkeypatch.setattr(stt_mod.importlib.util, "find_spec", lambda n: object())
    assert STT().available() is True
    monkeypatch.setattr(stt_mod.importlib.util, "find_spec", lambda n: None)
    assert STT().available() is False


def test_stt_transcribe_returns_text(monkeypatch):
    import sys
    import types
    fake = types.SimpleNamespace(
        transcribe=lambda audio, path_or_hf_repo=None, **kw: {"text": "  hello jarvis  "})
    monkeypatch.setitem(sys.modules, "mlx_whisper", fake)
    stt = STT()
    monkeypatch.setattr(stt, "available", lambda: True)
    audio = [0.2] * 2000  # past the empty/too-short guard (>=1600 samples, audible)
    assert stt.transcribe(audio) == "hello jarvis"


def test_stt_transcribe_skips_empty_audio(monkeypatch):
    import sys
    import types
    called = {"n": 0}

    def _t(audio, path_or_hf_repo=None, **kw):
        called["n"] += 1
        return {"text": "should not run"}

    monkeypatch.setitem(sys.modules, "mlx_whisper", types.SimpleNamespace(transcribe=_t))
    stt = STT()
    monkeypatch.setattr(stt, "available", lambda: True)
    assert stt.transcribe([]) == ""            # empty
    assert stt.transcribe([0.0] * 4000) == ""  # long but silent
    assert called["n"] == 0                     # mlx-whisper never touched


def test_stt_rejects_non_english_telugu_language(monkeypatch):
    import sys
    import types
    # Whisper "detects" Japanese on noise -> must be dropped (user speaks en/te).
    ja = types.SimpleNamespace(
        transcribe=lambda audio, path_or_hf_repo=None, **kw: {
            "text": "ご視聴ありがとうございました", "language": "ja"})
    monkeypatch.setitem(sys.modules, "mlx_whisper", ja)
    stt = STT()
    monkeypatch.setattr(stt, "available", lambda: True)
    assert stt.transcribe([0.2] * 4000) == ""

    te = types.SimpleNamespace(
        transcribe=lambda audio, path_or_hf_repo=None, **kw: {
            "text": "open notes", "language": "te"})
    monkeypatch.setitem(sys.modules, "mlx_whisper", te)
    assert stt.transcribe([0.2] * 4000) == "open notes"  # Telugu kept


def test_stt_construct_does_not_import_backend():
    STT()  # constructing never imports mlx_whisper


def test_stt_rejects_youtube_hallucination_phrases():
    from jarvis.voice.stt import _is_hallucination
    for phrase in ("Thank you for watching!", "thanks for watching", "you",
                   "Please subscribe", "Thank you."):
        assert _is_hallucination(phrase) is True
    # real commands are NOT rejected
    for phrase in ("open WhatsApp", "what's the weather", "thank you for opening Notes"):
        assert _is_hallucination(phrase) is False


# ---- mic -------------------------------------------------------------------

def test_mic_available_reflects_sounddevice(monkeypatch):
    from jarvis.voice import mic
    monkeypatch.setattr(mic.importlib.util, "find_spec", lambda n: object())
    assert mic.available() is True
    monkeypatch.setattr(mic.importlib.util, "find_spec", lambda n: None)
    assert mic.available() is False


def test_mic_record_raises_without_sounddevice(monkeypatch):
    from jarvis.voice import mic
    monkeypatch.setattr(mic, "available", lambda: False)
    with pytest.raises(RuntimeError, match="sounddevice"):
        mic.record_until_silence()


# ---- HUD -------------------------------------------------------------------

def test_hud_default_state_is_idle():
    h = HUD()
    assert h.state is HUDState.IDLE
    assert h.snapshot()["state"] == "idle"
    assert h.snapshot()["active"] is False


def test_hud_state_transitions():
    h = HUD()
    assert h.set_state(HUDState.LISTENING) is HUDState.LISTENING
    assert h.snapshot()["active"] is True
    h.set_state(HUDState.SPEAKING)
    assert h.state is HUDState.SPEAKING


def test_hud_accepts_string_state():
    h = HUD()
    h.set_state("thinking")
    assert h.state is HUDState.THINKING


def test_hud_amplitude_clamped():
    h = HUD()
    assert h.set_amplitude(2.0) == 1.0
    assert h.set_amplitude(-1.0) == 0.0
    h.set_state(HUDState.LISTENING)
    h.set_amplitude(0.5)
    assert h.snapshot()["amplitude"] == 0.5


def test_hud_idle_and_thinking_reset_amplitude():
    h = HUD(HUDState.LISTENING)
    h.set_amplitude(0.8)
    h.set_state(HUDState.THINKING)
    assert h.amplitude == 0.0
    h.set_amplitude(0.8)
    h.set_state(HUDState.IDLE)
    assert h.amplitude == 0.0


def test_overlay_html_path_points_at_existing_mock():
    p = overlay_html_path()
    assert p.endswith(os.path.join("docs", "mockups", "voice-hud-mock.html"))
    assert os.path.isfile(p)


def test_live_overlay_html_path_points_at_existing_file():
    p = live_overlay_html_path()
    assert p.endswith(os.path.join("docs", "mockups", "voice-hud-live.html"))
    assert os.path.isfile(p)


def test_set_state_writes_parseable_hud_json(tmp_path, monkeypatch):
    target = tmp_path / "hud.json"
    monkeypatch.setattr(hud_mod, "state_path", lambda: target)
    HUD().set_state(HUDState.LISTENING)
    data = json.loads(target.read_text())
    assert data["state"] == "listening"
    assert data["active"] is True


def test_set_amplitude_writes_parseable_hud_json(tmp_path, monkeypatch):
    monkeypatch.setattr(config_mod, "HOME", tmp_path)
    h = HUD()
    h.set_state(HUDState.LISTENING)
    h.set_amplitude(0.5)
    data = json.loads((tmp_path / "hud.json").read_text())
    assert data["state"] == "listening"
    assert data["amplitude"] == 0.5


def test_publish_tolerates_write_errors(monkeypatch):
    def boom():
        raise OSError("no disk")

    monkeypatch.setattr(hud_mod, "state_path", boom)
    HUD().set_state(HUDState.LISTENING)  # must not raise


def test_launch_overlay_raises_clear_error_when_pywebview_missing(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "webview":
            raise ImportError("no pywebview")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(RuntimeError, match="pywebview"):
        hud_mod.launch_overlay()


# ---- VoiceDaemon -----------------------------------------------------------

class FakeAgent:
    def __init__(self, reply: str = "hi"):
        self.reply = reply
        self.seen: list[str] = []

    def run(self, text: str) -> str:
        self.seen.append(text)
        return self.reply


@dataclass
class RecordingTTS:
    spoken: list[str] = field(default_factory=list)

    def speak(self, text: str, voice: str | None = None) -> bool:
        self.spoken.append(text)
        return True

    def stop(self) -> None:
        pass


class TrackingHUD(HUD):
    def __init__(self) -> None:
        super().__init__()
        self.history: list[HUDState] = [self.state]

    def set_state(self, state):
        s = super().set_state(state)
        self.history.append(s)
        return s


def test_daemon_handle_utterance_returns_reply_and_speaks():
    agent, tts, hud = FakeAgent("hi"), RecordingTTS(), TrackingHUD()
    d = VoiceDaemon(agent, tts=tts, hud=hud)
    assert d.handle_utterance("hello") == "hi"
    assert agent.seen == ["hello"]
    assert tts.spoken == ["hi"]


def test_daemon_drives_states_idle_to_idle():
    agent, hud = FakeAgent("hi"), TrackingHUD()
    d = VoiceDaemon(agent, tts=RecordingTTS(), hud=hud)
    d.handle_utterance("hello")
    assert hud.history == [
        HUDState.IDLE,
        HUDState.THINKING,
        HUDState.SPEAKING,
        HUDState.IDLE,
    ]
    assert hud.state is HUDState.IDLE


def test_daemon_listen_once_transcribes_then_handles(monkeypatch):
    agent, hud = FakeAgent("ok"), TrackingHUD()
    stt = STT()
    monkeypatch.setattr(stt, "transcribe", lambda p: "spoken text")
    d = VoiceDaemon(agent, tts=RecordingTTS(), stt=stt, hud=hud)
    assert d.listen_once("/tmp/a.wav") == "ok"
    assert agent.seen == ["spoken text"]
    assert hud.history[1] is HUDState.LISTENING


def test_daemon_defaults_construct_without_optional_deps():
    d = VoiceDaemon(FakeAgent())
    assert isinstance(d.tts, TTS)
    assert isinstance(d.stt, STT)
    assert isinstance(d.hud, HUD)


def test_handle_utterance_superseded_turn_does_not_speak():
    """Barge-in regression: if a new utterance supersedes one that's still
    generating, the old turn must NOT speak its stale reply (no two agents
    answering at once)."""
    import threading
    import time

    gate = threading.Event()

    class GatedAgent:
        def __init__(self):
            self.seen: list[str] = []

        def run(self, text: str) -> str:
            self.seen.append(text)
            gate.wait(2.0)  # block inside the turn until released
            return f"reply:{text}"

    agent, tts = GatedAgent(), RecordingTTS()
    d = VoiceDaemon(agent, tts=tts, hud=TrackingHUD())

    t = threading.Thread(target=lambda: d.handle_utterance("A"), daemon=True)
    t.start()
    for _ in range(400):  # wait until turn A is inside agent.run
        if agent.seen:
            break
        time.sleep(0.005)

    d.interrupt()   # barge-in: supersede A
    gate.set()      # let A's run() finish — it should now bail before speaking
    t.join(2.0)

    assert agent.seen == ["A"]          # A did run...
    assert "reply:A" not in tts.spoken  # ...but never spoke (superseded)


def test_is_echo_detects_self_reply_not_real_commands():
    agent = FakeAgent("Sure thing! Please paste the text you would like me to work with.")
    d = VoiceDaemon(agent, tts=RecordingTTS(), hud=TrackingHUD())
    d.handle_utterance("do something")  # records what Jarvis spoke
    # the mic hearing Jarvis's own words back = echo -> dropped
    assert d.is_echo("Sure thing, please paste the text you'd like me to work with.") is True
    # a genuine new command is NOT an echo
    assert d.is_echo("open WhatsApp with Aakash") is False
    assert d.is_echo("") is False


def test_handle_utterance_normal_turn_speaks():
    agent, tts = FakeAgent("hello"), RecordingTTS()
    d = VoiceDaemon(agent, tts=tts, hud=TrackingHUD())
    assert d.handle_utterance("hi") == "hello"
    assert tts.spoken == ["hello"]  # an un-superseded turn speaks normally


def test_daemon_menubar_raises_clear_error_when_rumps_missing(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "rumps":
            raise ImportError("no rumps")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(RuntimeError, match="rumps"):
        VoiceDaemon(FakeAgent()).menubar()

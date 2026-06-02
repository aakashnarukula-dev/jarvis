from __future__ import annotations

from jarvis.launchagent import AGENTS, install, plist


def test_agents_registered():
    assert AGENTS["com.jarvis.schedule"]["sub"] == "schedule"
    assert AGENTS["com.jarvis.voice"]["sub"] == "voice"


def test_plist_contents():
    p = plist("com.jarvis.voice", "voice", "crash")
    assert "com.jarvis.voice" in p
    assert "<string>voice</string>" in p
    assert "<key>RunAtLoad</key><true/>" in p
    assert "SuccessfulExit" in p  # crash -> restart only on failure
    sched = plist("com.jarvis.schedule", "schedule", True)
    assert "<key>KeepAlive</key><true/>" in sched  # always-on


def test_install_writes_plist(tmp_path):
    path = install("com.jarvis.schedule", dest_dir=tmp_path)
    assert path.exists() and path.name == "com.jarvis.schedule.plist"
    assert "<string>schedule</string>" in path.read_text()

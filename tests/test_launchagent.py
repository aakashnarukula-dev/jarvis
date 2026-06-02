from __future__ import annotations

from jarvis.appbundle import build_app, executable_path
from jarvis.launchagent import AGENTS, install, plist


def test_agents_registered():
    assert AGENTS["com.jarvis.schedule"]["sub"] == "schedule"
    assert AGENTS["com.jarvis.voice"]["sub"] == "voice"


def test_plist_contents():
    p = plist("com.jarvis.voice", ["/Apps/Jarvis.app/Contents/MacOS/Jarvis"], "crash",
              {"PATH": "/bin", "PYTHONHOME": "/base"})
    assert "com.jarvis.voice" in p
    assert "/Apps/Jarvis.app/Contents/MacOS/Jarvis" in p
    assert "<key>RunAtLoad</key><true/>" in p
    assert "SuccessfulExit" in p              # crash -> restart only on failure
    assert "<key>PYTHONHOME</key><string>/base</string>" in p
    sched = plist("com.jarvis.schedule", ["py", "-m", "jarvis", "schedule"], True,
                  {"PATH": "/bin"})
    assert "<key>KeepAlive</key><true/>" in sched  # always-on


def test_install_writes_plist(tmp_path):
    path = install("com.jarvis.schedule", dest_dir=tmp_path)
    assert path.exists() and path.name == "com.jarvis.schedule.plist"
    assert "<string>schedule</string>" in path.read_text()


def test_appbundle_names_it_jarvis(tmp_path):
    app = build_app(command="voice", dest=tmp_path / "Jarvis.app")
    info = (app / "Contents" / "Info.plist").read_text()
    assert "<key>CFBundleName</key><string>Jarvis Voice</string>" in info
    exe = executable_path(app)
    assert exe.exists()
    assert exe.stat().st_mode & 0o111            # executable bit set
    assert exe.stat().st_size > 1000             # a real interpreter binary, not a script

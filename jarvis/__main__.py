from __future__ import annotations

import sys


def main() -> None:
    args = sys.argv[1:]
    cmd = args[0] if args else "repl"

    if cmd == "dashboard":
        from jarvis.dashboard import run
        run()
    elif cmd == "voice":
        from jarvis.app import build_agent
        from jarvis.voice.daemon import VoiceDaemon
        daemon = VoiceDaemon(build_agent())
        try:
            daemon.menubar()
        except Exception as e:  # rumps missing or no GUI session
            print(f"voice menubar unavailable: {e}")
            print("install the voice extra:  pip install -e \".[voice]\"")
    else:
        from jarvis.repl import main as repl_main
        repl_main()


if __name__ == "__main__":
    main()

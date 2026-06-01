from __future__ import annotations

import sys


def main() -> None:
    args = sys.argv[1:]
    if not args:
        cmd = "tui"
    elif args[0].startswith("-"):
        cmd = "repl"  # bare flags (--auto/--learn) drive the plain REPL
    else:
        cmd = args[0]

    if cmd == "tui":
        try:
            from jarvis.tui import run
            run()
        except ImportError as e:
            print(f"TUI needs textual:  pip install -e \".[tui]\"   ({e})")
            from jarvis.repl import main as repl_main
            repl_main()
    elif cmd == "dashboard":
        from jarvis.dashboard import run
        run()
    elif cmd == "telegram":
        from jarvis.app import build_agent
        from jarvis.channels.telegram import TelegramChannel
        agent = build_agent(auto_approve=True)
        try:
            print("Jarvis on Telegram — text your bot. Ctrl-C to stop.")
            TelegramChannel().run(lambda text: agent.run(text))
        except Exception as e:
            print(f"telegram unavailable: {e}")
            print("set TELEGRAM_BOT_TOKEN (from @BotFather) and "
                  "TELEGRAM_ALLOWED_CHAT_IDS=<your chat id>")
    elif cmd == "whatsapp":
        from jarvis.app import build_agent
        from jarvis.channels.whatsapp import WhatsAppChannel
        agent = build_agent(auto_approve=True)
        try:
            print("Jarvis on WhatsApp Web — scan the QR once if prompted. Ctrl-C to stop.")
            WhatsAppChannel().run(lambda text: agent.run(text))
        except Exception as e:
            print(f"whatsapp unavailable: {e}")
            print("needs: pip install -e \".[browser]\" && playwright install chromium; "
                  "set WHATSAPP_ALLOWED_CONTACTS=<names> and WHATSAPP_AUTO_SEND=true to auto-reply")
    elif cmd in ("schedule", "daemon"):
        from jarvis.daemon import ProactiveDaemon
        d = ProactiveDaemon()
        n = d.load()
        print(f"proactive daemon: {n} scheduled job(s). ticking every 5s, Ctrl-C to stop.")
        try:
            d.run_forever()
        except KeyboardInterrupt:
            print("\nstopped")
    elif cmd == "voice":
        from jarvis.app import build_agent
        from jarvis.voice.daemon import VoiceDaemon
        daemon = VoiceDaemon(build_agent())
        try:
            daemon.menubar()
        except Exception as e:
            print(f"voice menubar unavailable: {e}")
            print("install the voice extra:  pip install -e \".[voice]\"")
    else:
        from jarvis.repl import main as repl_main
        repl_main()


if __name__ == "__main__":
    main()

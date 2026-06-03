from __future__ import annotations

import sys


def _voice_model(cfg) -> str:
    """Pick a voice model that RELIABLY calls tools (open apps, send messages).
    Preference:
    1) Gemini Flash if a key is set — fast AND excellent at tool use,
    2) the free Ollama Cloud model (gpt-oss:120b) — correct tool calls, ~5s,
    3) the configured cheap model as a last resort.
    Small local 7-8B models (llama3.2, qwen2.5) are excluded: they either botch
    tool selection or are far too slow (qwen2.5 took ~400s in testing)."""
    import os
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini/gemini-2.5-flash"
    if cfg.strong_model and "cloud" in cfg.strong_model:
        return cfg.strong_model
    return cfg.cheap_model


def main() -> None:
    args = sys.argv[1:]
    try:
        from jarvis.secrets import load_into_env
        load_into_env()  # make stored Keychain credentials available to every command
    except Exception:
        pass
    if not args:
        cmd = "tui"
    elif args[0].startswith("-"):
        cmd = "repl"  # bare flags (--auto/--learn) drive the plain REPL
    else:
        cmd = args[0]

    if cmd == "secret":
        import getpass
        from jarvis.secrets import SecretStore
        store = SecretStore()
        sub = args[1] if len(args) > 1 else "list"
        if sub == "set":
            name = args[2] if len(args) > 2 else input("name: ").strip()
            value = getpass.getpass(f"value for {name} (hidden, stored in Keychain): ")
            store.set(name, value)
            print(f"stored {name} in the macOS Keychain")
        elif sub in ("rm", "remove", "delete"):
            store.delete(args[2])
            print(f"removed {args[2]}")
        elif sub == "list":
            names = store.list_names()
            print("\n".join(names) if names else "(no credentials stored)")
        else:
            print("usage: python -m jarvis secret set|list|rm <NAME>")
        return

    if cmd == "tui":
        try:
            from jarvis.tui import run
            run()
        except ImportError as e:
            print(f"TUI needs textual:  pip install -e \".[tui]\"   ({e})")
            from jarvis.repl import main as repl_main
            repl_main()
    elif cmd == "serve":
        import os
        import uvicorn
        port = int(os.environ.get("JARVIS_SERVE_PORT", "8765"))
        print(f"Jarvis GUI backend on http://127.0.0.1:{port} — Ctrl-C to stop.")
        uvicorn.run("jarvis.server:app", host="127.0.0.1", port=port)
    elif cmd == "mcp-serve":
        # Expose Jarvis to other tools (Claude Code/Cursor) as an MCP server (stdio).
        from jarvis.mcp_server import MCPNotInstalled, serve
        try:
            serve()
        except MCPNotInstalled as e:
            print(e, file=sys.stderr)
            raise SystemExit(1)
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
    elif cmd == "login":
        from jarvis.tools.google import login
        print(login())
    elif cmd == "google-status":
        from jarvis.tools.google import status
        print("Google:", status())
    elif cmd in ("install-app", "uninstall-app"):
        from jarvis.appbundle import build_app, remove_app
        if cmd == "install-app":
            path = build_app()
            print(f"created {path}")
            print("Launch it once (open -a 'Jarvis Voice') and re-grant Accessibility "
                  "+ Microphone to 'Jarvis Voice' in System Settings — Privacy. Any "
                  "old 'Jarvis' / 'python3.13' entry can be removed.")
        else:
            remove_app()
            print("removed Jarvis Voice.app")
    elif cmd in ("install-agent", "uninstall-agent"):
        from jarvis.launchagent import install_all, uninstall_all
        if cmd == "install-agent":
            paths = install_all()
            print("installed + loaded LaunchAgents (start automatically at login):")
            for p in paths:
                print("  ", p)
            print('\n"Hey Jarvis" voice (menubar) + self-refine scheduler now run at login.')
            print("Grant Microphone permission when prompted so the wake-word can listen.")
        else:
            uninstall_all()
            print("removed Jarvis LaunchAgents (no longer starts at login)")
    elif cmd == "consolidate":
        from jarvis.config import Config
        from jarvis.consolidate import Consolidator
        from jarvis.memory import Memory
        from jarvis.router import ModelRouter
        from jarvis.usermodel import UserModel
        cfg = Config()
        router = ModelRouter(cfg)
        rep = Consolidator(cfg, router, Memory(cfg), usermodel=UserModel(cfg, router)).run()
        print(f"consolidated: {rep.get('facts_added', 0)} durable facts; "
              f"user-card updated: {rep.get('user_updated', False)}")
    elif cmd == "curate":
        import time
        from jarvis.config import Config
        from jarvis.curator import Curator, SkillUsage
        rep = Curator(Config(), SkillUsage()).run(now_ts=time.time())
        print(f"curator: active={len(rep.get('active', []))} "
              f"stale={len(rep.get('stale', []))} archived={len(rep.get('archived', []))}")
    elif cmd in ("schedule", "daemon"):
        from jarvis.daemon import ProactiveDaemon
        d = ProactiveDaemon()
        n = d.load()
        print(f"proactive daemon: {n} user job(s) + self-refine "
              "(consolidate hourly, curate daily). ticking every 5s, Ctrl-C to stop.")
        try:
            d.run_forever()
        except KeyboardInterrupt:
            print("\nstopped")
    elif cmd == "voice":
        from jarvis.app import build_agent
        from jarvis.config import Config
        from jarvis.voice.daemon import VoiceDaemon
        cfg = Config()
        # Voice needs a model that reliably CALLS TOOLS (open apps, send msgs).
        # auto_approve so AUTO/ASK tools never block on an un-answerable prompt
        # in the background agent; reflect/learn off for snappier replies.
        vm = _voice_model(cfg)
        cfg.cheap_model = cfg.strong_model = vm
        print(f"voice model: {vm}")
        daemon = VoiceDaemon(build_agent(cfg, auto_approve=True, reflect=False,
                                         learn=False, max_steps=6))
        # native Cocoa pill first (truly transparent); webview, then menubar fallbacks
        try:
            from jarvis.voice.native_widget import run as run_native
            run_native(daemon)
        except Exception as e:
            print(f"native widget failed ({e}); trying webview")
            try:
                from jarvis.voice.widget import VoiceWidget
                w = VoiceWidget(daemon)
                if w.available():
                    w.run()
                else:
                    daemon.menubar()
            except Exception as e2:
                print(f"voice UI error: {e2}")
                print("install the voice extra:  pip install -e \".[voice]\"")
                try:
                    daemon.menubar()
                except Exception:
                    pass
    else:
        from jarvis.repl import main as repl_main
        repl_main()


if __name__ == "__main__":
    main()

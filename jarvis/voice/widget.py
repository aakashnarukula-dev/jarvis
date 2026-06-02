from __future__ import annotations

import json
import math
import threading
import time


class VoiceWidget:
    """Floating, always-on-top animated waveform pill (the Air Prompt look).

    Bars react to the mic while LISTENING, pulse while THINKING, and animate
    amber while SPEAKING. Click the pill or say "Hey Jarvis" to talk. Pushes the
    daemon's live HUD state into the webview ~20x/sec via ``window.jarvisState``.
    """

    def __init__(self, daemon) -> None:
        self.daemon = daemon
        self.window = None

    # called from JS (pywebview.api.toggle) when the pill is clicked
    def toggle(self):
        threading.Thread(target=self._handle, daemon=True).start()
        return True

    def _handle(self) -> None:
        try:
            self.daemon.listen()
        except Exception:
            pass

    def available(self) -> bool:
        import importlib.util
        return importlib.util.find_spec("webview") is not None

    def run(self) -> None:
        import webview

        from jarvis.voice.hud import live_overlay_html_path
        x, y = self._position()
        self.window = webview.create_window(
            "Jarvis", url="file://" + live_overlay_html_path(), js_api=self,
            width=150, height=46, x=x, y=y, frameless=True, easy_drag=True,
            on_top=True, transparent=True, resizable=False,
        )
        webview.start(self._on_start)

    def _make_transparent(self) -> None:
        """Force the native NSWindow + every WKWebView fully transparent —
        pywebview's `transparent` flag alone leaves a black box on recent macOS."""
        try:
            import WebKit
            from AppKit import NSApp, NSColor
            clear = NSColor.clearColor()

            def clear_view(view):
                try:
                    # every view's CALayer is a candidate black background
                    try:
                        layer = view.layer()
                        if layer is not None:
                            layer.setBackgroundColor_(clear.CGColor())
                            layer.setOpaque_(False)
                    except Exception:
                        pass
                    if isinstance(view, WebKit.WKWebView):
                        try:
                            view.setValue_forKey_(False, "drawsBackground")
                        except Exception:
                            pass
                        try:
                            view.setUnderPageBackgroundColor_(clear)
                        except Exception:
                            pass
                    for sub in (view.subviews() or []):
                        clear_view(sub)
                except Exception:
                    pass

            for win in NSApp.windows():
                try:
                    win.setOpaque_(False)
                    win.setBackgroundColor_(clear)
                    win.setHasShadow_(False)
                    clear_view(win.contentView())
                except Exception:
                    pass
        except Exception:
            pass

    @staticmethod
    def _position():
        try:
            from AppKit import NSScreen
            sw = int(NSScreen.mainScreen().frame().size.width)
            return (sw - 150) // 2, 50
        except Exception:
            return 600, 50

    def _on_start(self) -> None:
        # AppKit mutations must run on the main thread; schedule a few retries in
        # case the WKWebView attaches to the window hierarchy a beat late.
        def schedule():
            try:
                from PyObjCTools import AppHelper
                AppHelper.callAfter(self._make_transparent)
            except Exception:
                self._make_transparent()
        for delay in (0.3, 0.9, 1.8):
            threading.Timer(delay, schedule).start()
        threading.Thread(target=self._push_loop, daemon=True).start()
        threading.Thread(target=self._wake_loop, daemon=True).start()

    def _wake_loop(self) -> None:
        try:
            from jarvis.voice.wakeword import WakeWord
            wake = WakeWord()
            if wake.available():
                wake.listen(lambda: self.daemon.listen())
        except Exception:
            pass

    def _push_loop(self) -> None:
        tt = 0.0
        while True:
            tt += 0.05
            try:
                snap = self.daemon.hud.snapshot()
                state = snap.get("state", "idle")
                amp = float(snap.get("amplitude", 0) or 0.0)
                # synthesize motion for states without a real amplitude signal
                if state == "speaking":
                    amp = 0.4 + 0.4 * abs(math.sin(tt * 8))
                elif state == "thinking":
                    amp = 0.25 + 0.15 * math.sin(tt * 4)
                payload = json.dumps({"state": state,
                                      "amplitude": max(0.0, min(1.0, amp))})
                if self.window is not None:
                    self.window.evaluate_js(f"window.jarvisState={payload}")
            except Exception:
                pass
            time.sleep(0.05)

"""Native Cocoa floating waveform pill — drawn directly with pyobjc so it's
truly transparent (no WKWebView layer fighting). A borderless, always-on-top,
click-through-to-talk pill whose bars react to the mic (listening), pulse
(thinking) and animate amber (speaking). Falls back handled by the caller.
"""

from __future__ import annotations

import math
import threading
import time

W, H = 150, 46
PILL_W, PILL_H = 138, 34
_COL = {
    "idle": (0.27, 0.91, 1.0), "listening": (0.27, 0.91, 1.0),
    "thinking": (0.61, 0.55, 1.0), "speaking": (1.0, 0.82, 0.48),
}
_REST = [4, 9, 14, 9, 14, 9, 4]
_STATUS_ITEM = None  # strong refs so the menu-bar item + target survive
_MENU_TARGET = None


def _open_desktop() -> None:
    """Launch the Jarvis Desktop (Tauri) GUI from the menu-bar menu. Prefers the
    installed .app, falls back to the built dev binary, then `tauri dev`."""
    import os
    import subprocess
    from pathlib import Path

    import jarvis

    repo = Path(jarvis.__file__).resolve().parent.parent
    app = Path.home() / "Applications" / "Jarvis Desktop.app"
    debug_bin = repo / "desktop" / "src-tauri" / "target" / "debug" / "jarvis-desktop"
    try:
        if app.exists():
            subprocess.Popen(["open", str(app)])
        elif debug_bin.exists():
            subprocess.Popen([str(debug_bin)], cwd=str(repo / "desktop"))
        else:
            subprocess.Popen(["npm", "run", "tauri", "dev"], cwd=str(repo / "desktop"),
                             env={**os.environ})
    except Exception:
        pass


def run(daemon) -> None:
    import objc
    from AppKit import (
        NSApplication, NSApplicationActivationPolicyAccessory, NSBackingStoreBuffered,
        NSBezierPath, NSColor, NSImage, NSMenu, NSMenuItem, NSScreen, NSStatusBar,
        NSStatusWindowLevel, NSTimer, NSVariableStatusItemLength, NSView, NSWindow,
        NSWindowCollectionBehaviorCanJoinAllSpaces, NSWindowCollectionBehaviorStationary,
        NSWindowStyleMaskBorderless,
    )
    from Foundation import NSMakeRect, NSObject

    def rgba(c, a):
        return NSColor.colorWithCalibratedRed_green_blue_alpha_(c[0], c[1], c[2], a)

    class PillView(NSView):
        def initWithFrame_(self, frame):
            self = objc.super(PillView, self).initWithFrame_(frame)
            if self is not None:
                self._t = 0.0
            return self

        def isOpaque(self):
            return False

        def tick_(self, _timer):
            self._t += 0.05
            self.setNeedsDisplay_(True)

        def mouseDown_(self, _event):
            threading.Thread(target=daemon.listen, daemon=True).start()

        def drawRect_(self, _rect):
            snap = daemon.hud.snapshot()
            state = snap.get("state", "idle")
            amp = float(snap.get("amplitude", 0) or 0.0)
            if state == "speaking":
                amp = 0.4 + 0.4 * abs(math.sin(self._t * 8))
            elif state == "thinking":
                amp = 0.25 + 0.15 * math.sin(self._t * 4)
            col = _COL.get(state, _COL["idle"])
            active = state != "idle"

            b = self.bounds()
            px = (b.size.width - PILL_W) / 2.0
            py = (b.size.height - PILL_H) / 2.0
            pill = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(px, py, PILL_W, PILL_H), PILL_H / 2.0, PILL_H / 2.0)
            rgba((0.05, 0.07, 0.11), 0.72).set()
            pill.fill()
            border = rgba(col, 0.55) if active else rgba((1, 1, 1), 0.10)
            border.set()
            pill.setLineWidth_(1.0)
            pill.stroke()

            ocx, ocy = px + 9 + 8, py + PILL_H / 2.0
            orb = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(ocx - 8, ocy - 8, 16, 16))
            rgba((0.11, 0.22, 0.31), 1.0).set()
            orb.fill()
            if active:
                inner = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(ocx - 4, ocy - 4, 8, 8))
                rgba(col, 0.95).set()
                inner.fill()

            n = 7
            bw = 2.2          # bar width
            gap = 7.0         # centre-to-centre spacing (tighter, bars sit nearer)
            maxbar = PILL_H / 2.0 - 5.0   # half-height cap: total bar <= PILL_H-10
            span = (n - 1) * gap
            # centre the cluster in the area between the orb and the right edge
            area_l = ocx + 12
            area_r = px + PILL_W - 10
            bx0 = area_l + max(0.0, (area_r - area_l - span) / 2.0)
            rgba(col, 0.95).set()
            for i in range(n):
                rest = _REST[i] / 14.0
                live = abs(math.sin(self._t * 7 + i * 0.9))
                v = rest * 0.4 + 0.6 * live * amp
                if v > 1.0:
                    v = 1.0   # never let a bar exceed the pill
                h = max(1.3, maxbar * v)
                x = bx0 + i * gap
                NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                    NSMakeRect(x, ocy - h, bw, h * 2), 1, 1).fill()

    class MenuTarget(NSObject):
        def listen_(self, _sender):
            threading.Thread(target=daemon.listen, daemon=True).start()

        def toggleWidget_(self, _sender):
            win = self._win
            if win.isVisible():
                win.orderOut_(None)
            else:
                win.orderFront_(None)

        def openDesktop_(self, _sender):
            threading.Thread(target=_open_desktop, daemon=True).start()

        def quit_(self, _sender):
            NSApplication.sharedApplication().terminate_(None)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    scr = NSScreen.mainScreen().frame()
    x = (scr.size.width - W) / 2.0
    y = scr.size.height - 120  # near the top
    win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(x, y, W, H), NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False)
    win.setOpaque_(False)
    win.setBackgroundColor_(NSColor.clearColor())
    win.setHasShadow_(False)
    win.setLevel_(NSStatusWindowLevel)
    win.setMovableByWindowBackground_(True)
    win.setCollectionBehavior_(
        NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorStationary)
    view = PillView.alloc().initWithFrame_(NSMakeRect(0, 0, W, H))
    win.setContentView_(view)
    win.makeKeyAndOrderFront_(None)

    # menu-bar icon with Listen / Show-Hide / Quit (kept as module-strong refs so
    # the status item + its weakly-referenced target are never GC'd)
    global _STATUS_ITEM, _MENU_TARGET
    _MENU_TARGET = target = MenuTarget.alloc().init()
    target._win = win
    _STATUS_ITEM = NSStatusBar.systemStatusBar().statusItemWithLength_(
        NSVariableStatusItemLength)
    btn = _STATUS_ITEM.button()
    try:
        img = NSImage.imageWithSystemSymbolName_accessibilityDescription_("waveform", "Jarvis")
        img.setTemplate_(True)
        btn.setImage_(img)
    except Exception:
        btn.setTitle_("◉")
    menu = NSMenu.alloc().init()
    for title, sel, key in (
        ("Listen", "listen:", "l"),
        ("Open Jarvis Desktop", "openDesktop:", "o"),
        ("Show / Hide Widget", "toggleWidget:", "h"),
    ):
        mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, sel, key)
        mi.setTarget_(target)
        menu.addItem_(mi)
    menu.addItem_(NSMenuItem.separatorItem())
    q = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Quit Jarvis", "quit:", "q")
    q.setTarget_(target)
    menu.addItem_(q)
    _STATUS_ITEM.setMenu_(menu)

    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        0.05, view, "tick:", None, True)

    def wake():
        # Hands-free listening. If a USB mic is connected we run a continuous VAD
        # loop (no wake word: "if my USB mic is connected it means I want to
        # speak") which also gives us barge-in. Otherwise we fall back to the
        # "Hey Jarvis" wake word. We re-check USB presence every few seconds so
        # plugging the mic in switches modes live; whichever listener is active
        # is stopped and the other started.
        from jarvis.voice import vad
        from jarvis.voice.wakeword import WakeWord

        active = None  # ("vad", VadListener) | ("wake", WakeWord)

        def stop_active():
            nonlocal active
            if active is None:
                return
            try:
                active[1].stop()
            except Exception:
                pass
            active = None

        def start_vad():
            nonlocal active
            # USB mic just became active -> futuristic "I'm awake & listening" cue,
            # then start capturing AFTER it finishes (so it doesn't pollute the mic).
            try:
                from jarvis.voice import sounds
                sounds.play_wake()
            except Exception:
                pass
            print("[vad] always-listening active (USB mic) — just talk, no wake word",
                  flush=True)
            time.sleep(2.2)  # let the activation cue play out before we listen
            listener = vad.VadListener()

            def _loop():
                try:
                    listener.run(daemon)
                except Exception:
                    pass
            threading.Thread(target=_loop, daemon=True).start()
            active = ("vad", listener)

        def start_wake():
            nonlocal active
            w = WakeWord()
            if not w.available():
                return

            def _loop():
                try:
                    w.listen(lambda: daemon.listen())
                except Exception:
                    pass
            threading.Thread(target=_loop, daemon=True).start()
            active = ("wake", w)

        def refresh_devices():
            # PortAudio caches the device list at init, so a USB mic connected
            # AFTER startup is invisible until re-init. Refresh it while the
            # active listener releases the mic (via mic_preempt).
            from jarvis.voice import mic
            mic.mic_preempt.set()
            time.sleep(0.2)
            try:
                import sounddevice as sd
                sd._terminate()
                sd._initialize()
            except Exception:
                pass
            vad._presence_cache = None  # bust the presence cache
            mic.mic_preempt.clear()

        while True:
            # Refresh devices in wake/idle mode so plugging in the USB mic is seen
            # (in VAD mode we keep the stream uninterrupted).
            if active is None or active[0] == "wake":
                refresh_devices()
            try:
                want = "vad" if vad.usb_mic_present(force=True) else "wake"
            except Exception:
                want = "wake"
            if active is None or active[0] != want:
                stop_active()
                time.sleep(0.3)  # let the old listener drop the mic
                (start_vad if want == "vad" else start_wake)()
            time.sleep(3.0)

    def watch_trigger():
        # the Desktop backend asks for a listen via this file; we own the mic
        try:
            from jarvis.voice import trigger
            trigger.watch(lambda: daemon.listen())
        except Exception:
            pass

    def watch_dictate():
        # the Desktop chat mic asks for dictation (record -> text, no acting)
        try:
            from jarvis.voice import trigger
            trigger.watch_dictate(lambda: daemon.dictate())
        except Exception:
            pass

    threading.Thread(target=wake, daemon=True).start()
    threading.Thread(target=watch_trigger, daemon=True).start()
    threading.Thread(target=watch_dictate, daemon=True).start()
    app.run()

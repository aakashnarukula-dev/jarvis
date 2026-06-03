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


_TAG_QUIT_GUI = 42    # grey "Quit Jarvis GUI" when the GUI isn't running
_TAG_OPEN_VOICE = 43  # grey "Open Jarvis Voice" when the GUI (which hosts the pill) is up


def _gui_running() -> bool:
    """True if the Jarvis GUI (Tauri shell) process is alive — even when its
    window is minimised or hidden. Used to enable/disable 'Quit Jarvis GUI'."""
    import subprocess
    try:
        r = subprocess.run(["pgrep", "-f", "Jarvis.app/Contents"],
                           capture_output=True)
        return r.returncode == 0 and bool(r.stdout.strip())
    except Exception:
        return False


def _gui_on_screen() -> bool:
    """True when the Jarvis GUI window is on screen. Used to dock the voice pill:
    while the GUI is visible it renders the pill in its own titlebar, so we hide
    this floating one; when the GUI is closed/minimised we show it again."""
    try:
        from Quartz import (
            CGWindowListCopyWindowInfo, kCGNullWindowID,
            kCGWindowListOptionOnScreenOnly,
        )
        wins = CGWindowListCopyWindowInfo(
            kCGWindowListOptionOnScreenOnly, kCGNullWindowID) or []
        for w in wins:
            if w.get("kCGWindowOwnerName") == "Jarvis":
                b = w.get("kCGWindowBounds", {}) or {}
                if b.get("Height", 0) > 200:  # the main window, not chrome
                    return True
    except Exception:
        pass
    return False


def _open_desktop() -> None:
    """Launch the Jarvis GUI (Tauri) from the menu-bar menu. Prefers the
    installed .app, falls back to the built dev binary, then `tauri dev`."""
    import os
    import subprocess
    from pathlib import Path

    import jarvis

    repo = Path(jarvis.__file__).resolve().parent.parent
    app = Path.home() / "Applications" / "Jarvis.app"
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

        def validateMenuItem_(self, item):
            # Cocoa calls this before showing the menu (autoenablesItems).
            tag = item.tag()
            if tag == _TAG_QUIT_GUI:
                return _gui_running()  # nothing to quit if the GUI is gone
            if tag == _TAG_OPEN_VOICE:
                return not _gui_on_screen()  # pill is in the GUI titlebar already
            return True

        def pollGui_(self, _timer):
            # Dock-follow: hide this floating pill while the GUI is on screen
            # (its titlebar shows the pill instead); restore it when the GUI is
            # closed/minimised. Authoritative over manual Show/Hide.
            win = self._win
            present = _gui_on_screen()
            if present and win.isVisible():
                win.orderOut_(None)
            elif (not present) and (not win.isVisible()):
                win.orderFront_(None)

        def openVoice_(self, _sender):
            # Voice is always running; "open" = surface its floating widget.
            self._win.orderFront_(None)

        def openDesktop_(self, _sender):
            threading.Thread(target=_open_desktop, daemon=True).start()

        def quitVoice_(self, _sender):
            NSApplication.sharedApplication().terminate_(None)

        def quitGui_(self, _sender):
            # Quit ONLY the Jarvis GUI (this voice agent keeps running). Kills the
            # Tauri shell + the Python backend it spawned.
            def _kill():
                import subprocess
                for pat in ("Jarvis.app/Contents", "jarvis serve"):
                    try:
                        subprocess.run(["pkill", "-f", pat], capture_output=True)
                    except Exception:
                        pass
            threading.Thread(target=_kill, daemon=True).start()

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
        ("Open Jarvis Voice", "openVoice:", "v"),
        ("Open Jarvis GUI", "openDesktop:", "o"),
    ):
        mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, sel, key)
        mi.setTarget_(target)
        if sel == "openVoice:":
            mi.setTag_(_TAG_OPEN_VOICE)  # validateMenuItem_ greys it when GUI is up
        menu.addItem_(mi)
    menu.addItem_(NSMenuItem.separatorItem())
    for title, sel, key in (
        ("Quit Jarvis GUI", "quitGui:", ""),
        ("Quit Jarvis Voice", "quitVoice:", "q"),
    ):
        mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, sel, key)
        mi.setTarget_(target)
        if sel == "quitGui:":
            mi.setTag_(_TAG_QUIT_GUI)  # so validateMenuItem_ can grey it when gone
        menu.addItem_(mi)
    _STATUS_ITEM.setMenu_(menu)

    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        0.05, view, "tick:", None, True)
    # poll the GUI window so the floating pill auto-docks (hide while GUI open)
    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        0.4, target, "pollGui:", None, True)

    def wake():
        # Asleep until "Hey Jarvis" (the reliable, noise-robust openWakeWord
        # detector — no transcription). On wake: a cue, then the VAD session
        # handles every utterance + barge-in until 5 min of silence, then back to
        # asleep. Mic = system default (USB if connected, else the built-in).
        from jarvis.voice import sounds, vad
        from jarvis.voice.wakeword import WakeWord

        def on_wake():
            print("[voice] heard 'Hey Jarvis' — waking", flush=True)
            try:
                sounds.play_wake()  # futuristic 'awake' cue
            except Exception:
                pass
            try:
                vad.VadListener(session_timeout=300).run(daemon)  # blocks until 5-min idle
            except Exception:
                pass

        w = WakeWord()
        if w.available():
            w.listen(on_wake)
        else:
            # no wake-word model installed -> continuous VAD session as a fallback
            try:
                vad.VadListener(session_timeout=10 ** 9).run(daemon)
            except Exception:
                pass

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

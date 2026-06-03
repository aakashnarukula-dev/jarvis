"""Native Cocoa floating waveform pill — drawn directly with pyobjc so it's
truly transparent (no WKWebView layer fighting). A borderless, always-on-top,
click-through-to-talk pill whose bars react to the mic (listening), pulse
(thinking) and animate amber (speaking). Falls back handled by the caller.
"""

from __future__ import annotations

import math
import threading
import time

W, H = 90, 32
PILL_W, PILL_H = 70, 25
_COL = {
    "idle": (0.40, 0.45, 0.53), "listening": (0.27, 0.91, 1.0),
    "thinking": (0.61, 0.55, 1.0), "speaking": (1.0, 0.82, 0.48),
}
_REST = [4, 9, 14, 9, 14, 9, 4]
_STATUS_ITEM = None  # strong refs so the menu-bar item + target survive
_MENU_TARGET = None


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

        def mouseDown_(self, event):
            # Double-click opens the Jarvis GUI. A single click does nothing — it
            # no longer fires a manual listen (which played the wake cue each time;
            # in USB mode Jarvis is already listening continuously anyway).
            if event.clickCount() >= 2:
                threading.Thread(target=_open_desktop, daemon=True).start()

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

            cy = py + PILL_H / 2.0  # vertical centre for the waveform bars

            n = 7
            bw = 2.0          # bar width (matches the GUI pill: 2px)
            gap = 5.0         # centre-to-centre spacing (matches the GUI pill: 2px bar + 3px gap)
            maxbar = PILL_H / 2.0 - 5.0   # half-height cap: total bar <= PILL_H-10
            span = (n - 1) * gap
            # centre the waveform across the whole pill interior (no orb now)
            area_l = px + 10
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
                    NSMakeRect(x, cy - h, bw, h * 2), 1, 1).fill()

    class MenuTarget(NSObject):
        def listen_(self, _sender):
            threading.Thread(target=daemon.listen, daemon=True).start()

        def toggleWidget_(self, _sender):
            win = self._win
            if win.isVisible():
                win.orderOut_(None)
            else:
                win.orderFront_(None)

        def menuNeedsUpdate_(self, _menu):
            # Called right before the menu opens (we're its delegate). HIDE the
            # context-irrelevant items rather than greying them.
            try:
                on_screen = _gui_on_screen()
                # "Jarvis Voice is open" = the pill is showing — floating, or docked
                # in the GUI titlebar while the GUI is up.
                voice_visible = on_screen or self._win.isVisible()
                self._open_voice_item.setHidden_(voice_visible)  # already open -> hide "Open"
                self._quit_voice_item.setHidden_(on_screen)  # voice quit hidden while GUI up
                self._open_gui_item.setHidden_(on_screen)    # already open -> hide "Open"
                running = _gui_running()
                self._toggle_gui_item.setHidden_(not running)  # only toggle a running GUI
                self._quit_gui_item.setHidden_(not running)  # nothing to quit
            except Exception:
                pass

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

        def toggleGui_(self, _sender):
            # Toggle WITHOUT quitting: if the GUI is the frontmost app, hide it;
            # if it's behind other windows OR hidden, bring it to the front.
            def _toggle():
                import subprocess
                try:
                    front = subprocess.run(
                        ["osascript", "-e",
                         'tell application "System Events" to name of first '
                         'process whose frontmost is true'],
                        capture_output=True, text=True).stdout.strip()
                except Exception:
                    front = ""
                if front == "Jarvis":  # upfront -> hide
                    subprocess.run(
                        ["osascript", "-e",
                         'tell application "System Events" to set visible of '
                         '(every process whose name is "Jarvis") to false'],
                        capture_output=True)
                else:  # behind other windows or hidden -> surface it
                    subprocess.run(["open", "-a", "Jarvis"], capture_output=True)
                    subprocess.run(
                        ["osascript", "-e",
                         'tell application "System Events" to set visible of '
                         '(every process whose name is "Jarvis") to true'],
                        capture_output=True)
            threading.Thread(target=_toggle, daemon=True).start()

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
    # Top-center, flush with the screen top: the pill is centred in the window, so
    # offset by half the padding (the extra few px clip harmlessly off-screen).
    y = scr.size.height - (H + PILL_H) / 2.0 - 2.5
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

    def _add(title, sel, key):
        mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, sel, key)
        mi.setTarget_(target)
        menu.addItem_(mi)
        return mi

    target._open_voice_item = _add("Open Jarvis Voice", "openVoice:", "v")
    target._open_gui_item = _add("Open Jarvis GUI", "openDesktop:", "o")
    target._toggle_gui_item = _add("Show / Hide Jarvis GUI", "toggleGui:", "h")
    menu.addItem_(NSMenuItem.separatorItem())
    target._quit_gui_item = _add("Quit Jarvis GUI", "quitGui:", "")
    target._quit_voice_item = _add("Quit Jarvis Voice", "quitVoice:", "q")
    menu.setDelegate_(target)  # menuNeedsUpdate_ hides context-irrelevant items
    _STATUS_ITEM.setMenu_(menu)

    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        0.05, view, "tick:", None, True)
    # poll the GUI window so the floating pill auto-docks (hide while GUI open)
    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        0.4, target, "pollGui:", None, True)

    def wake():
        # USB mic = "I want to talk". When a USB mic is connected, Jarvis wakes
        # and listens continuously (no "Hey Jarvis" needed). When it's unplugged
        # (the built-in MacBook mic becomes default), Jarvis sleeps. Plugging /
        # unplugging the USB mic is the wake / sleep switch.
        #
        # Presence is checked via system_profiler (mic.usb_audio_connected), which
        # reads CoreAudio directly and — unlike a PortAudio re-scan — is safe to
        # poll WHILE the audio stream is open. A monitor thread stops the VAD the
        # moment the mic is unplugged (unplugging doesn't reliably error the
        # already-open stream, so we can't wait for that).
        import time as _t

        from jarvis.voice import mic, sounds, vad

        while True:
            # Asleep: cheap PortAudio re-scan to wait for the USB mic (no stream
            # open here, so refreshing is safe + free of subprocess cost).
            while True:
                mic.refresh_devices()
                if vad.usb_mic_present(force=True):
                    break
                _t.sleep(1.5)
            print("[voice] USB mic connected — listening (no wake word)", flush=True)
            try:
                sounds.play_wake()  # futuristic 'awake' cue
            except Exception:
                pass

            listener = vad.VadListener(require_usb=True)

            def monitor(lst=listener):
                # Listening: the stream is open so we CAN'T refresh PortAudio;
                # detect an unplug via system_profiler (CoreAudio, non-disruptive).
                while not lst._stop:
                    if not mic.usb_audio_connected():
                        print("[voice] USB mic unplugged — sleeping", flush=True)
                        lst.stop()
                        return
                    _t.sleep(2.0)

            threading.Thread(target=monitor, daemon=True).start()
            try:
                listener.run(daemon)  # blocks until the monitor stops it
            except Exception:
                pass
            _t.sleep(0.5)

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

#!/usr/bin/env python3
"""Render the Jarvis app icon — a white waveform on a dark rounded square — and
install it for both the GUI (desktop/src-tauri/icons) and the voice agent
(jarvis/assets/voice_icon.icns).

    .venv/bin/python scripts/make_icon.py

Uses pyobjc (no Pillow dep) to draw a 1024px master, then sips/iconutil to make
the sized PNGs + .icns.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from AppKit import (
    NSBitmapImageFileTypePNG, NSBitmapImageRep, NSBezierPath,
    NSCalibratedRGBColorSpace, NSColor, NSGraphicsContext,
)
from Foundation import NSMakeRect

REPO = Path(__file__).resolve().parent.parent
GUI_ICONS = REPO / "desktop" / "src-tauri" / "icons"
VOICE_ICNS = REPO / "jarvis" / "assets" / "voice_icon.icns"

S = 1024
# audio-waveform bar heights (fraction of the max half-height), centre-weighted.
# 8 bars, kept clear of the edges (not edge-to-edge).
BARS = [0.42, 0.72, 0.52, 1.0, 0.62, 0.86, 0.48, 0.68]


def _rgb(r, g, b, a=1.0):
    return NSColor.colorWithCalibratedRed_green_blue_alpha_(r, g, b, a)


def _draw_master(path: Path) -> None:
    rep = NSBitmapImageRep.alloc().\
        initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
            None, S, S, 8, 4, True, False, NSCalibratedRGBColorSpace, 0, 0)
    ctx = NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.setCurrentContext_(ctx)

    # rounded-square background with a subtle top->bottom dark gradient
    inset = S * 0.07
    radius = S * 0.235
    rect = NSMakeRect(inset, inset, S - 2 * inset, S - 2 * inset)
    bg = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, radius, radius)
    _rgb(0, 0, 0, 1).set()  # pitch black background
    bg.fill()
    _rgb(1, 1, 1, 0.06).set()
    bg.setLineWidth_(S * 0.006)
    bg.stroke()

    # white waveform bars, centred
    n = len(BARS)
    bw = S * 0.052
    gap = S * 0.076          # centre-to-centre spacing
    maxbar = S * 0.30        # tallest bar half-height
    total = (n - 1) * gap
    cx = S / 2.0
    cy = S / 2.0
    x0 = cx - total / 2.0
    NSColor.whiteColor().set()
    for i, frac in enumerate(BARS):
        h = max(bw, maxbar * frac)
        x = x0 + i * gap - bw / 2.0
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(x, cy - h, bw, 2 * h), bw / 2.0, bw / 2.0).fill()

    NSGraphicsContext.restoreGraphicsState()
    png = rep.representationUsingType_properties_(NSBitmapImageFileTypePNG, {})
    png.writeToFile_atomically_(str(path), True)


def _sips(src: Path, size: int, dst: Path) -> None:
    subprocess.run(["sips", "-z", str(size), str(size), str(src), "--out", str(dst)],
                   check=True, capture_output=True)


def _build_icns(master: Path, out: Path) -> None:
    with tempfile.TemporaryDirectory() as td:
        iconset = Path(td) / "icon.iconset"
        iconset.mkdir()
        for base in (16, 32, 128, 256, 512):
            _sips(master, base, iconset / f"icon_{base}x{base}.png")
            _sips(master, base * 2, iconset / f"icon_{base}x{base}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out)],
                       check=True, capture_output=True)


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        master = Path(td) / "master.png"
        _draw_master(master)

        # GUI (Tauri) icons
        GUI_ICONS.mkdir(parents=True, exist_ok=True)
        _sips(master, 32, GUI_ICONS / "32x32.png")
        _sips(master, 64, GUI_ICONS / "64x64.png")
        _sips(master, 128, GUI_ICONS / "128x128.png")
        _sips(master, 256, GUI_ICONS / "128x128@2x.png")
        _sips(master, 1024, GUI_ICONS / "icon.png")
        _build_icns(master, GUI_ICONS / "icon.icns")

        # Voice agent icon
        VOICE_ICNS.parent.mkdir(parents=True, exist_ok=True)
        _build_icns(master, VOICE_ICNS)

    print(f"icons written -> {GUI_ICONS} and {VOICE_ICNS}")


if __name__ == "__main__":
    main()

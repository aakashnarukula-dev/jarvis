import { useEffect, useRef, useState } from "react";
import { subscribeVoice, voiceListen } from "../lib/api";
import type { VoiceStateName } from "../lib/types";

// Mirrors the native floating pill (jarvis/voice/native_widget.py) so the widget
// looks identical whether it's docked in this titlebar (GUI open) or floating
// (GUI closed). Driven by the same cross-process voice state over /api/voice/state.
const COLORS: Record<string, string> = {
  idle: "rgba(150,165,185,0.85)",
  listening: "rgba(70,200,255,0.95)",
  thinking: "rgba(180,150,255,0.95)",
  speaking: "rgba(70,235,170,0.95)",
};
const REST = [4, 7, 10, 12, 10, 7, 4];
const N = REST.length;

export function VoicePill() {
  const [state, setState] = useState<VoiceStateName>("idle");
  const stateRef = useRef<VoiceStateName>("idle");
  const ampRef = useRef(0);
  const barsRef = useRef<(HTMLSpanElement | null)[]>([]);

  useEffect(() => {
    return subscribeVoice((s) => {
      setState(s.state);
      stateRef.current = s.state;
      ampRef.current = s.amplitude ?? 0;
    });
  }, []);

  useEffect(() => {
    let raf = 0;
    let t = 0;
    const loop = () => {
      t += 0.05;
      const st = stateRef.current;
      let amp = ampRef.current;
      if (st === "speaking") amp = 0.4 + 0.4 * Math.abs(Math.sin(t * 8));
      else if (st === "thinking") amp = 0.25 + 0.15 * Math.sin(t * 4);
      for (let i = 0; i < N; i++) {
        const bar = barsRef.current[i];
        if (!bar) continue;
        const rest = REST[i] / 14;
        const live = Math.abs(Math.sin(t * 7 + i * 0.9));
        const v = Math.min(1, rest * 0.4 + 0.6 * live * amp);
        bar.style.height = `${Math.max(2, 14 * v)}px`;
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, []);

  const col = COLORS[state] ?? COLORS.idle;
  const active = state !== "idle";

  return (
    <button
      type="button"
      onClick={() => voiceListen().catch(() => {})}
      title={`Jarvis Voice — ${state} (click to listen)`}
      className="pointer-events-auto flex items-center gap-2 rounded-full border px-2.5 py-[3px] transition-colors"
      style={{
        background: "rgba(13,18,28,0.72)",
        borderColor: active ? col : "rgba(255,255,255,0.10)",
      }}
    >
      <span
        className="flex h-3.5 w-3.5 items-center justify-center rounded-full"
        style={{ background: "rgba(28,56,79,1)" }}
      >
        {active && (
          <span className="h-2 w-2 rounded-full" style={{ background: col }} />
        )}
      </span>
      <span className="flex h-[14px] items-center gap-[3px]">
        {REST.map((_, i) => (
          <span
            key={i}
            ref={(el) => {
              barsRef.current[i] = el;
            }}
            className="w-[2px] rounded-full"
            style={{ height: "3px", background: col }}
          />
        ))}
      </span>
    </button>
  );
}

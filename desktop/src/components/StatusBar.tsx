import { useEffect } from "react";
import { Activity, CircleDollarSign, Cpu } from "lucide-react";
import { getCost, getStatus, subscribeVoice } from "../lib/api";
import { useStore } from "../lib/store";
import { cn } from "../lib/cn";
import type { VoiceStateName } from "../lib/types";

const voiceColor: Record<VoiceStateName, string> = {
  idle: "text-muted",
  listening: "text-accent",
  thinking: "text-amber-400",
  speaking: "text-emerald-400",
};

// Bottom bar: model, today's cost, live voice state (SSE).
export function StatusBar() {
  const status = useStore((s) => s.status);
  const setStatus = useStore((s) => s.setStatus);
  const voice = useStore((s) => s.voiceState);
  const setVoiceState = useStore((s) => s.setVoiceState);

  // Poll status + cost; subscribe to the voice SSE.
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const [st, cost] = await Promise.all([
          getStatus(),
          getCost().catch(() => null),
        ]);
        if (alive) {
          setStatus(cost ? { ...st, cost_usd: cost.today_usd } : st);
        }
      } catch {
        if (alive) setStatus(null);
      }
    };
    void tick();
    const id = setInterval(tick, 5000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [setStatus]);

  useEffect(() => {
    const unsub = subscribeVoice(setVoiceState);
    return unsub;
  }, [setVoiceState]);

  return (
    <footer className="flex h-7 shrink-0 items-center justify-between border-t border-border bg-panel px-3 text-[11px] text-muted">
      <div className="flex items-center gap-4">
        <span className="flex items-center gap-1.5">
          <Cpu size={12} />
          {status?.model ?? "—"}
        </span>
        <span className="flex items-center gap-1.5">
          <CircleDollarSign size={12} />
          ${status ? status.cost_usd.toFixed(4) : "0.0000"} today
        </span>
      </div>
      <div className="flex items-center gap-4">
        {status ? (
          <span className="hidden sm:inline" title="Today's usage — resets at midnight">
            in {status.tokens_in} · out {status.tokens_out} · {status.tool_calls}{" "}
            calls
          </span>
        ) : null}
        <span className={cn("flex items-center gap-1.5", voiceColor[voice.state])}>
          <Activity size={12} />
          {voice.state}
        </span>
      </div>
    </footer>
  );
}

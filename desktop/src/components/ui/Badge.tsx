import type { HTMLAttributes } from "react";
import { cn } from "../../lib/cn";

type Tone = "default" | "accent" | "low" | "medium" | "high" | "muted";

const tones: Record<Tone, string> = {
  default: "border-border text-fg bg-bg",
  accent: "border-accent/50 text-accent bg-accent/10",
  muted: "border-border text-muted bg-transparent",
  low: "border-emerald-500/40 text-emerald-400 bg-emerald-500/10",
  medium: "border-amber-500/40 text-amber-400 bg-amber-500/10",
  high: "border-red-500/40 text-red-400 bg-red-500/10",
};

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: Tone;
}

export function Badge({ className, tone = "default", ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide",
        tones[tone],
        className,
      )}
      {...props}
    />
  );
}

/** Map a tool/risk string to a badge tone. */
export function riskTone(risk: string): Tone {
  if (risk === "low" || risk === "medium" || risk === "high") return risk;
  return "default";
}

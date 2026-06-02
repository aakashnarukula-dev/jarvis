import { motion } from "framer-motion";
import {
  Archive,
  Play,
  Sparkles,
  TrendingUp,
  type LucideIcon,
} from "lucide-react";
import type { SkillTimelineEntry, SkillTimelineKind } from "../../lib/types";

const kindMeta: Record<
  SkillTimelineKind,
  { icon: LucideIcon; ring: string; dot: string; label: string }
> = {
  created: {
    icon: Sparkles,
    ring: "border-accent/60 bg-accent/15 text-accent",
    dot: "bg-accent",
    label: "created",
  },
  used: {
    icon: Play,
    ring: "border-border bg-bg text-muted",
    dot: "bg-muted",
    label: "used",
  },
  improved: {
    icon: TrendingUp,
    ring: "border-emerald-500/60 bg-emerald-500/15 text-emerald-400",
    dot: "bg-emerald-400",
    label: "improved",
  },
  retired: {
    icon: Archive,
    ring: "border-red-500/50 bg-red-500/10 text-red-400",
    dot: "bg-red-400",
    label: "retired",
  },
};

/** The Hermes "self-improving loop made visible" — animated vertical timeline. */
export function SkillTimeline({ entries }: { entries: SkillTimelineEntry[] }) {
  if (!entries.length) {
    return (
      <p className="py-4 text-center text-xs text-muted">No history yet.</p>
    );
  }
  return (
    <ol className="relative ml-1 space-y-0">
      {entries.map((e, i) => {
        const meta = kindMeta[e.kind] ?? kindMeta.used;
        const Icon = meta.icon;
        const isLast = i === entries.length - 1;
        return (
          <motion.li
            key={i}
            initial={{ opacity: 0, x: -6 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: i * 0.04, duration: 0.18 }}
            className="relative flex gap-3 pb-4"
          >
            {/* connector line */}
            {!isLast ? (
              <span className="absolute left-[11px] top-6 h-full w-px bg-border" />
            ) : null}
            {/* node */}
            <span
              className={`relative z-10 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border ${meta.ring}`}
            >
              <Icon size={12} />
            </span>
            <div className="min-w-0 flex-1 pt-0.5">
              <div className="flex items-center gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-fg">
                  {meta.label}
                </span>
                <span className="text-[10px] text-muted">{e.ts}</span>
              </div>
              {e.note ? (
                <p className="mt-0.5 break-words text-[12px] leading-relaxed text-muted">
                  {e.note}
                </p>
              ) : null}
            </div>
          </motion.li>
        );
      })}
    </ol>
  );
}

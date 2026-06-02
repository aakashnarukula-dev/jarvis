import { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { getSkill } from "../../lib/api";
import type { SkillDetail } from "../../lib/types";
import { Spinner } from "../../components/ui";

/**
 * Hover/click popover anchored to a `/skill` chip in the transcript.
 * Lazily fetches getSkill(name).description on open.
 */
export function SkillDocPopover({
  name,
  onClose,
}: {
  name: string;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<SkillDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setErr(null);
    getSkill(name)
      .then((d) => alive && setDetail(d))
      .catch((e: unknown) => alive && setErr(e instanceof Error ? e.message : String(e)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [name]);

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0, y: 4, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 4, scale: 0.98 }}
        transition={{ duration: 0.12 }}
        className="absolute bottom-full left-0 z-20 mb-1.5 w-72 rounded-md border border-border bg-panel p-3 shadow-xl"
        onMouseLeave={onClose}
      >
        <div className="mb-1 flex items-center justify-between">
          <span className="text-[12px] font-semibold text-accent">/{name}</span>
        </div>
        {loading ? (
          <div className="flex items-center gap-2 text-xs text-muted">
            <Spinner size={13} /> loading…
          </div>
        ) : err ? (
          <p className="text-xs text-red-400">{err}</p>
        ) : (
          <p className="text-[12px] leading-relaxed text-fg">
            {detail?.description || "No description."}
          </p>
        )}
      </motion.div>
    </AnimatePresence>
  );
}

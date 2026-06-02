import type { ReactNode } from "react";
import { motion } from "framer-motion";
import { RotateCw } from "lucide-react";
import { Button } from "../components/ui";

/**
 * Consistent panel chrome: header (title + subtitle + actions) and a scrollable
 * body with a panel-entrance transition. Phase 2 agents fill in `children`.
 */
export function PanelShell({
  title,
  subtitle,
  actions,
  onReload,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  onReload?: () => void;
  children: ReactNode;
}) {
  return (
    <motion.div
      className="flex h-full flex-col"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.16, ease: "easeOut" }}
    >
      <header className="flex items-center justify-between gap-3 border-b border-border px-5 py-3">
        <div className="min-w-0">
          <h1 className="text-sm font-semibold text-fg">{title}</h1>
          {subtitle ? (
            <p className="truncate text-xs text-muted">{subtitle}</p>
          ) : null}
        </div>
        <div className="flex items-center gap-2">
          {actions}
          {onReload ? (
            <Button size="icon" variant="ghost" onClick={onReload} title="Reload">
              <RotateCw size={14} />
            </Button>
          ) : null}
        </div>
      </header>
      <div className="flex-1 overflow-auto p-5">{children}</div>
    </motion.div>
  );
}

export function ErrorNote({ error }: { error: string }) {
  return (
    <div className="rounded-md border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-400">
      {error}
    </div>
  );
}

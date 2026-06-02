import { useEffect, useRef } from "react";
import { motion } from "framer-motion";
import { useStore } from "../lib/store";
import { PANELS } from "../panels";
import { cn } from "../lib/cn";

// Keyboard-first sidebar: up/down to move focus, enter to activate.
export function Sidebar() {
  const activePanel = useStore((s) => s.activePanel);
  const setPanel = useStore((s) => s.setPanel);
  const listRef = useRef<HTMLDivElement>(null);

  function onKeyDown(e: React.KeyboardEvent) {
    const idx = PANELS.findIndex((p) => p.id === activePanel);
    if (e.key === "ArrowDown" || e.key === "j") {
      e.preventDefault();
      setPanel(PANELS[(idx + 1) % PANELS.length].id);
    } else if (e.key === "ArrowUp" || e.key === "k") {
      e.preventDefault();
      setPanel(PANELS[(idx - 1 + PANELS.length) % PANELS.length].id);
    } else if (e.key === "Enter") {
      e.preventDefault();
      setPanel(activePanel);
    }
  }

  // keep the active button focusable target in view
  useEffect(() => {
    const el = listRef.current?.querySelector<HTMLButtonElement>(
      `[data-panel="${activePanel}"]`,
    );
    el?.scrollIntoView({ block: "nearest" });
  }, [activePanel]);

  return (
    <nav
      className="flex h-full w-52 shrink-0 flex-col border-r border-border bg-panel"
      aria-label="Panels"
    >
      <div className="flex items-center gap-2 border-b border-border px-4 py-3">
        <span className="text-base font-bold text-accent">◆</span>
        <span className="text-sm font-bold tracking-wide text-fg">JARVIS</span>
      </div>

      <div
        ref={listRef}
        role="listbox"
        aria-activedescendant={`panel-${activePanel}`}
        tabIndex={0}
        onKeyDown={onKeyDown}
        className="flex-1 space-y-0.5 overflow-auto p-2 outline-none"
      >
        {PANELS.map((p) => {
          const Icon = p.icon;
          const active = p.id === activePanel;
          return (
            <button
              key={p.id}
              id={`panel-${p.id}`}
              data-panel={p.id}
              role="option"
              aria-selected={active}
              onClick={() => setPanel(p.id)}
              className={cn(
                "relative flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-left text-[13px] transition-colors",
                active
                  ? "bg-bg text-accent"
                  : "text-muted hover:bg-bg/50 hover:text-fg",
              )}
            >
              {active ? (
                <motion.span
                  layoutId="sidebar-active"
                  className="absolute left-0 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-full bg-accent"
                />
              ) : null}
              <Icon size={15} className="shrink-0" />
              <span>{p.label}</span>
            </button>
          );
        })}
      </div>

      <div className="border-t border-border px-3 py-2 text-[10px] text-muted">
        ⌘K command palette
      </div>
    </nav>
  );
}

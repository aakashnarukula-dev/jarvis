import { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { CornerDownLeft } from "lucide-react";
import { useStore } from "../lib/store";
import { PANELS } from "../panels";
import { voiceListen } from "../lib/api";
import { cn } from "../lib/cn";

interface Command {
  id: string;
  label: string;
  hint?: string;
  run: () => void;
}

// Tiny subsequence fuzzy matcher (good enough for a 9-panel palette).
function fuzzy(query: string, text: string): boolean {
  if (!query) return true;
  const q = query.toLowerCase();
  const t = text.toLowerCase();
  let i = 0;
  for (const ch of t) {
    if (ch === q[i]) i++;
    if (i === q.length) return true;
  }
  return i === q.length;
}

export function CommandPalette() {
  const open = useStore((s) => s.paletteOpen);
  const setOpen = useStore((s) => s.setPaletteOpen);
  const setPanel = useStore((s) => s.setPanel);

  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const commands = useMemo<Command[]>(() => {
    const jumps: Command[] = PANELS.map((p) => ({
      id: `panel:${p.id}`,
      label: `Go to ${p.label}`,
      hint: "panel",
      run: () => setPanel(p.id),
    }));
    const actions: Command[] = [
      {
        id: "action:voice-listen",
        label: "Voice: start listening",
        hint: "action",
        run: () => void voiceListen(),
      },
      {
        id: "action:settings",
        label: "Open Settings",
        hint: "action",
        run: () => setPanel("settings"),
      },
    ];
    return [...jumps, ...actions];
  }, [setPanel]);

  const filtered = useMemo(
    () => commands.filter((c) => fuzzy(query, c.label)),
    [commands, query],
  );

  useEffect(() => {
    if (open) {
      setQuery("");
      setActive(0);
      // focus after mount
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [open]);

  useEffect(() => {
    setActive(0);
  }, [query]);

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Escape") {
      setOpen(false);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => Math.min(a + 1, filtered.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const cmd = filtered[active];
      if (cmd) {
        cmd.run();
        setOpen(false);
      }
    }
  }

  return (
    <AnimatePresence>
      {open ? (
        <motion.div
          className="fixed inset-0 z-[60] flex items-start justify-center bg-black/50 pt-[18vh]"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          onClick={() => setOpen(false)}
        >
          <motion.div
            className="w-full max-w-lg overflow-hidden rounded-lg border border-border bg-panel shadow-2xl"
            initial={{ scale: 0.97, y: -8 }}
            animate={{ scale: 1, y: 0 }}
            exit={{ scale: 0.97, y: -8 }}
            transition={{ duration: 0.12 }}
            onClick={(e) => e.stopPropagation()}
            onKeyDown={onKeyDown}
          >
            <input
              ref={inputRef}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Jump to a panel or run an action…"
              className="w-full border-b border-border bg-transparent px-4 py-3 text-sm text-fg placeholder:text-muted focus:outline-none"
            />
            <div className="max-h-80 overflow-auto p-1.5">
              {filtered.length === 0 ? (
                <div className="px-3 py-6 text-center text-xs text-muted">
                  No matches.
                </div>
              ) : (
                filtered.map((c, i) => (
                  <button
                    key={c.id}
                    onMouseEnter={() => setActive(i)}
                    onClick={() => {
                      c.run();
                      setOpen(false);
                    }}
                    className={cn(
                      "flex w-full items-center justify-between gap-2 rounded-md px-3 py-2 text-left text-[13px]",
                      i === active ? "bg-bg text-accent" : "text-fg",
                    )}
                  >
                    <span>{c.label}</span>
                    <span className="flex items-center gap-2 text-[10px] uppercase text-muted">
                      {c.hint}
                      {i === active ? <CornerDownLeft size={12} /> : null}
                    </span>
                  </button>
                ))
              )}
            </div>
          </motion.div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}

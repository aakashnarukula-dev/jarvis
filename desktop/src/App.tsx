import { useEffect } from "react";
import { Sidebar } from "./components/Sidebar";
import { StatusBar } from "./components/StatusBar";
import { CommandPalette } from "./components/CommandPalette";
import { useStore } from "./lib/store";
import { PANEL_MAP } from "./panels";
import { VoicePill } from "./components/VoicePill";

export default function App() {
  const activePanel = useStore((s) => s.activePanel);
  const togglePalette = useStore((s) => s.togglePalette);
  const setPaletteOpen = useStore((s) => s.setPaletteOpen);

  // Global ⌘K / Ctrl+K toggles the command palette.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        togglePalette();
      } else if (e.key === "Escape") {
        setPaletteOpen(false);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [togglePalette, setPaletteOpen]);

  const ActivePanel = PANEL_MAP[activePanel].component;

  return (
    <div className="flex h-full flex-col">
      <Titlebar />
      <div className="flex min-h-0 flex-1">
        <Sidebar />
        <main className="min-w-0 flex-1 overflow-hidden bg-bg">
          <ActivePanel />
        </main>
      </div>
      <StatusBar />
      <CommandPalette />
    </div>
  );
}

// Draggable window strip. We use BOTH `data-tauri-drag-region` and a
// programmatic `startDragging()` on mouse-down — the data attribute alone is
// unreliable with an overlay title bar, so the explicit call guarantees the
// window moves. Left padding clears the macOS traffic lights.
function Titlebar() {
  function onMouseDown(e: React.MouseEvent) {
    if (e.button !== 0) return;
    // don't start a drag from an interactive control
    if ((e.target as HTMLElement).closest("button,input,a,select,textarea")) return;
    if (!("__TAURI_INTERNALS__" in window)) return; // plain browser dev: no-op
    import("@tauri-apps/api/window")
      .then(({ getCurrentWindow }) => getCurrentWindow().startDragging())
      .catch(() => {});
  }
  return (
    <div
      data-tauri-drag-region
      onMouseDown={onMouseDown}
      className="relative flex h-9 shrink-0 select-none items-center border-b border-border bg-panel pl-[80px] pr-3"
      style={{ cursor: "grab" }}
    >
      <span className="pointer-events-none flex items-center gap-2">
        <span className="text-sm font-bold text-accent">◆</span>
        <span className="text-xs font-bold tracking-[0.2em] text-fg">JARVIS</span>
      </span>
      {/* Jarvis Voice widget, docked dead-center in the titlebar. It rides with
          the window when you drag it. The floating native pill hides while this
          window is on screen (the voice agent polls for it). */}
      <div className="pointer-events-none absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2">
        <VoicePill />
      </div>
    </div>
  );
}

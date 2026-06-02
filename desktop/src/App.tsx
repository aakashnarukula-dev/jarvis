import { useEffect } from "react";
import { Sidebar } from "./components/Sidebar";
import { StatusBar } from "./components/StatusBar";
import { CommandPalette } from "./components/CommandPalette";
import { useStore } from "./lib/store";
import { PANEL_MAP } from "./panels";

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

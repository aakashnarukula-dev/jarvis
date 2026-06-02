import { create } from "zustand";
import type { Status, VoiceState } from "./types";

export type PanelId =
  | "chat"
  | "canvas"
  | "skills"
  | "skillhub"
  | "memory"
  | "tools"
  | "screenshots"
  | "messaging"
  | "contacts"
  | "schedule"
  | "models"
  | "settings";

interface AppState {
  // navigation
  activePanel: PanelId;
  setPanel: (panel: PanelId) => void;

  // live status (StatusBar)
  status: Status | null;
  setStatus: (status: Status | null) => void;

  // live voice state (StatusBar / Chat)
  voiceState: VoiceState;
  setVoiceState: (voice: VoiceState) => void;

  // command palette
  paletteOpen: boolean;
  setPaletteOpen: (open: boolean) => void;
  togglePalette: () => void;
}

export const useStore = create<AppState>((set) => ({
  activePanel: "chat",
  setPanel: (activePanel) => set({ activePanel, paletteOpen: false }),

  status: null,
  setStatus: (status) => set({ status }),

  voiceState: { state: "idle", amplitude: 0 },
  setVoiceState: (voiceState) => set({ voiceState }),

  paletteOpen: false,
  setPaletteOpen: (paletteOpen) => set({ paletteOpen }),
  togglePalette: () => set((s) => ({ paletteOpen: !s.paletteOpen })),
}));

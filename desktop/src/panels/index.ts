import type { ComponentType } from "react";
import {
  Bot,
  CalendarClock,
  Cpu,
  MessageSquare,
  Settings as SettingsIcon,
  Sparkles,
  Brain,
  Users,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import type { PanelId } from "../lib/store";

import Chat from "./Chat";
import Skills from "./Skills";
import Memory from "./Memory";
import Tools from "./Tools";
import Messaging from "./Messaging";
import Contacts from "./Contacts";
import Schedule from "./Schedule";
import Models from "./Models";
import Settings from "./Settings";

export interface PanelDef {
  id: PanelId;
  label: string;
  icon: LucideIcon;
  component: ComponentType;
}

/** The 9 panels, in sidebar order (see docs/desktop-spec.md). */
export const PANELS: PanelDef[] = [
  { id: "chat", label: "Chat", icon: Bot, component: Chat },
  { id: "skills", label: "Skills", icon: Sparkles, component: Skills },
  { id: "memory", label: "Memory", icon: Brain, component: Memory },
  { id: "tools", label: "Tools", icon: Wrench, component: Tools },
  { id: "messaging", label: "Messaging", icon: MessageSquare, component: Messaging },
  { id: "contacts", label: "Contacts", icon: Users, component: Contacts },
  { id: "schedule", label: "Schedule", icon: CalendarClock, component: Schedule },
  { id: "models", label: "Models", icon: Cpu, component: Models },
  { id: "settings", label: "Settings", icon: SettingsIcon, component: Settings },
];

export const PANEL_MAP: Record<PanelId, PanelDef> = Object.fromEntries(
  PANELS.map((p) => [p.id, p]),
) as Record<PanelId, PanelDef>;

import type { ComponentType } from "react";
import {
  Bot,
  CalendarClock,
  Camera,
  Cpu,
  LayoutDashboard,
  MessageSquare,
  Settings as SettingsIcon,
  Sparkles,
  Brain,
  Store,
  Users,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import type { PanelId } from "../lib/store";

import Chat from "./Chat";
import Canvas from "./Canvas";
import Skills from "./Skills";
import SkillHub from "./SkillHub";
import Memory from "./Memory";
import Tools from "./Tools";
import Screenshots from "./Screenshots";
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
  { id: "canvas", label: "Canvas", icon: LayoutDashboard, component: Canvas },
  { id: "skills", label: "Skills", icon: Sparkles, component: Skills },
  { id: "skillhub", label: "Skill Hub", icon: Store, component: SkillHub },
  { id: "memory", label: "Memory", icon: Brain, component: Memory },
  { id: "tools", label: "Tools", icon: Wrench, component: Tools },
  { id: "screenshots", label: "Screenshots", icon: Camera, component: Screenshots },
  { id: "messaging", label: "Messaging", icon: MessageSquare, component: Messaging },
  { id: "contacts", label: "Contacts", icon: Users, component: Contacts },
  { id: "schedule", label: "Schedule", icon: CalendarClock, component: Schedule },
  { id: "models", label: "Models", icon: Cpu, component: Models },
  { id: "settings", label: "Settings", icon: SettingsIcon, component: Settings },
];

export const PANEL_MAP: Record<PanelId, PanelDef> = Object.fromEntries(
  PANELS.map((p) => [p.id, p]),
) as Record<PanelId, PanelDef>;

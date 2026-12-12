import { layout } from "./layout";

export interface Badge {
  text: string;
  color: string;
}

export function badgeFor(state: string): Badge {
  const c = layout().colors;
  return state === "connected"
    ? { text: "Connected", color: c.badge_connected }
    : { text: "Disconnect", color: c.badge_disconnected };
}

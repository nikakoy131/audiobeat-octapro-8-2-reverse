// Link indicator (contracts/link-ui.md): bars glyph + text in the empty top row; a click opens the
// Connection dialog. All wording comes from the pure `linkView`.
import { el } from "../dom";
import { element } from "../layout";
import { fmtDuration, linkView } from "../link";
import type { LinkStats, MixerState } from "../types";
import type { Ctx, View } from "./ctx";

const BAR_H = [4, 7, 10, 13];

function barsSvg(lit: number): string {
  const rects = BAR_H.map((h, i) => `<rect x="${i * 4}" y="${14 - h}" width="3" height="${h}" fill="currentColor" opacity="${i < lit ? 1 : 0.28}"/>`);
  return `<svg width="15" height="14" viewBox="0 0 15 14" aria-hidden="true">${rects.join("")}</svg>`;
}

const ms = (v: number | null): string => (v === null ? "-" : fmtDuration(v));

export function tooltip(l: LinkStats | null, ageMs: number | null): string {
  if (!l) return "No link data yet";
  const cls = (n: string, c: LinkStats["op"]): string =>
    c && c.samples > 0 ? `${n}: last ${ms(c.last_ms)}, p95 ${ms(c.p95_ms)}, max ${ms(c.max_ms)}` : `${n}: no samples`;
  const lines = [
    cls("Writes and short replies", l.op), cls("Block reads", l.block),
    `Timeout ${ms(l.timeout_ms)}, heartbeat every ${ms(l.heartbeat_interval_ms)}`,
    `Stale frames ${l.stale_frames}, timeouts ${l.timeouts_total}`,
  ];
  if (l.mtu !== null) lines.push(`MTU ${l.mtu}${l.mtu_low ? " (below 185, the amp may not answer reliably)" : ""}`);
  if (ageMs !== null) lines.push(`Last link update ${fmtDuration(ageMs)} ago`);
  return lines.join("\n");
}

export function mountLinkStatus(ctx: Ctx, now: () => number = Date.now): View {
  const box = el("div", { id: "link", cls: "link link-good", rect: element("link"), val: true });
  const glyph = el("span", { cls: "link-bars" });
  const text = el("span", { cls: "link-text" });
  box.append(glyph, text);
  box.addEventListener("click", (e) => {
    e.stopPropagation();
    ctx.dispatch({ type: "open_dialog", kind: "connection" });
  });
  ctx.root.append(box);
  let latest: MixerState | null = null;
  const render = (): void => {
    const s = latest;
    if (!s) return;
    const v = linkView({ state: s.connection, transport: s.transport, reconnecting: s.reconnecting, stats_at: s.link_at },
      s.link, s.pending_count, false, now());
    box.style.display = v.visible ? "" : "none";
    box.className = `link ${v.cls}`;
    box.setAttribute("data-level", v.level);
    text.textContent = v.visible ? v.text : "";
    glyph.innerHTML = v.visible ? barsSvg(v.bars) : "";
    box.title = tooltip(s.link, s.link_at === null ? null : now() - s.link_at);
  };
  // the engine-stuck rule needs a clock even when no event arrives
  setInterval(render, 1000);
  return {
    update(s: MixerState): void {
      latest = s;
      render();
    },
  };
}

// "Link>>" label and one link checkbox per channel (research.md C10).
import { el } from "../dom";
import { element } from "../layout";
import { linkChecked } from "../store";
import type { MixerState } from "../types";
import { check } from "./assets";
import type { Ctx, View } from "./ctx";
import { inactiveButton } from "./widgets";

export function mountLinkRow(ctx: Ctx): View {
  const boxes: HTMLElement[] = [];
  ctx.root.append(inactiveButton("link_label", element("link_label"), "Link>>", "plain"));
  for (let n = 1; n <= 10; n++) {
    const ch = n;
    const r = element(`link_${n}`);
    const box = el("div", { id: `link_${n}`, cls: "chk", rect: r, val: true, title: "Link groups are not read back from the amp" });
    box.addEventListener("click", () => ctx.dispatch({ type: "toggle_link", ch }));
    ctx.root.append(box, el("div", { cls: "lbl", rect: { x: r.x + 17, y: r.y, w: 36, h: r.h }, text: `CH${n}` }));
    boxes.push(box);
  }
  return {
    update(s: MixerState): void {
      boxes.forEach((b, i) => {
        const on = linkChecked(s, i + 1);
        b.classList.toggle("on", on);
        b.innerHTML = (on ? check() : "") + `<span class="sr">${on ? "on" : "off"}</span>`;
      });
    },
  };
}

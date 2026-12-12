// Route matrix: 10 outputs x 14 inputs (data-model.md "Matrix column model"). A cell edits one
// crosspoint of one output row; typing replaces the value, Enter / focus-out confirms (clamped
// 0..100), invalid text and Escape revert without any engine call.
import { el } from "../dom";
import { element, layout } from "../layout";
import { COL_LABELS, ROUTE_COLS, ROUTE_ROWS, parseRouteText, routeLevel, routeName } from "../route";
import type { MixerState } from "../types";
import { arrowDown, arrowRight } from "./assets";
import type { Ctx, View } from "./ctx";
import { inactiveButton } from "./widgets";

export function mountRouteMatrix(ctx: Ctx): View {
  const rep = layout().repeat;
  const wrap = el("div", { cls: "route-wrap hidden-view" });
  wrap.style.cssText = "position:absolute;left:0;top:0;width:0;height:0";
  wrap.append(el("div", { id: "route_panel", cls: "route-panel", rect: element("route_panel") }));
  const hdr0 = element("rt_hdr_1");
  const cell0 = element("rt_cell_1_1");
  const row0 = element("rt_row_1");
  const hdrs: HTMLElement[] = [];
  for (let c = 1; c <= ROUTE_COLS; c++) {
    const h = el("div", { id: `rt_hdr_${c}`, cls: "rt-hdr", rect: { ...hdr0, x: hdr0.x + (c - 1) * rep.rt_col_pitch } });
    h.append(el("span", { text: COL_LABELS[c - 1] }), el("span", { cls: "rt-arrow", html: arrowDown() }));
    hdrs.push(h);
  }
  wrap.append(...hdrs);
  const cells: HTMLElement[][] = [];
  let latest: MixerState | null = null;
  const edit = el("input", { id: "rt_edit", cls: "rt-edit hidden-view" });
  edit.type = "text";
  edit.spellcheck = false;
  let editing: { ch: number; col: number } | null = null;
  const finish = (confirm: boolean): void => {
    const e = editing;
    editing = null;
    if (!e || !latest) return;
    const text = edit.value;
    const pct = confirm ? parseRouteText(text) : null;
    const cur = routeLevel(latest.channels[e.ch - 1], e.col, latest.master.low_source);
    if (pct !== null && pct !== cur) ctx.dispatch({ type: "set_route", ch: e.ch, col: e.col, pct });
    ctx.dispatch({ type: "select_route_cell", sel: null });
  };
  edit.addEventListener("keydown", (ev) => {
    ev.stopPropagation();
    if (ev.key === "Enter") finish(true);
    else if (ev.key === "Escape") finish(false);
  });
  edit.addEventListener("blur", () => finish(true));
  for (let r = 1; r <= ROUTE_ROWS; r++) {
    const row: HTMLElement[] = [];
    for (let c = 1; c <= ROUTE_COLS; c++) {
      const b = el("div", {
        id: `rt_cell_${r}_${c}`, cls: `rt-cell${c % 2 === 0 ? " right" : ""}${r % 2 === 0 ? " alt" : ""}`, val: true,
        rect: { x: cell0.x + (c - 1) * rep.rt_col_pitch, y: cell0.y + (r - 1) * rep.rt_row_pitch, w: cell0.w, h: cell0.h },
      });
      b.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (!latest || latest.connection !== "connected") return;
        ctx.dispatch({ type: "select_route_cell", sel: { ch: r, col: c } });
      });
      row.push(b);
      wrap.append(b);
    }
    cells.push(row);
    const lab = el("div", { id: `rt_row_${r}`, cls: "rt-row", rect: { ...row0, y: row0.y + (r - 1) * rep.rt_row_pitch } });
    lab.append(el("span", { cls: "rt-arrow-r", html: arrowRight() }), el("span", { text: `CH${r}` }));
    wrap.append(lab);
  }
  const rst = inactiveButton("rt_rst", element("rt_rst"), "RST", "rt-rst");
  wrap.append(rst, edit);
  ctx.root.append(wrap);

  return {
    update(s: MixerState): void {
      latest = s;
      const show = s.view === "route";
      wrap.classList.toggle("hidden-view", !show);
      for (let r = 1; r <= ROUTE_ROWS; r++) {
        for (let c = 1; c <= ROUTE_COLS; c++) {
          const lv = routeLevel(s.channels[r - 1], c, s.master.low_source);
          cells[r - 1][c - 1].textContent = lv === null ? "" : String(lv);
          cells[r - 1][c - 1].classList.toggle("sel", s.route_sel?.ch === r && s.route_sel.col === c);
        }
      }
      for (let c = 1; c <= 6; c++) hdrs[c - 1].firstElementChild!.textContent = routeName(c, s.master.low_source)?.replace(/^(HL|LL)/, "IN") ?? "";
      const sel = s.route_sel;
      if (show && s.connection === "connected" && sel) {
        const b = cells[sel.ch - 1][sel.col - 1];
        edit.style.cssText = b.style.cssText;
        edit.classList.remove("hidden-view");
        if (!editing || editing.ch !== sel.ch || editing.col !== sel.col) {
          editing = { ch: sel.ch, col: sel.col };
          edit.value = b.textContent ?? "";
          edit.focus();
          edit.select();
        }
      } else {
        editing = null;
        edit.classList.add("hidden-view");
      }
    },
  };
}

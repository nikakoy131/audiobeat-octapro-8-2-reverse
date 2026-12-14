// Route matrix: 10 outputs x 14 inputs (data-model.md "Matrix column model"). A cell edits one
// crosspoint of one output row. Keys as the original (behaviour-report-2): Up/Down and the wheel
// step 1 and write the whole row at once, Tab/Shift+Tab walk the cells row-major, Return and
// focus-out write the typed value (clamped 0..100, decimals rounded, even when unchanged);
// invalid text and Escape revert without any engine call (deliberate difference).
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
  const stored = (ch: number, col: number): number =>
    latest ? routeLevel(latest.channels[ch - 1], col, latest.master.low_source) ?? 0 : 0;
  const send = (ch: number, col: number, pct: number): void => {
    ctx.dispatch({ type: "set_route", ch, col, pct });
  };
  // Return and focus-out write the typed value even when unchanged (as the original); invalid
  // text reverts and writes nothing (deliberate difference, layout.json)
  const commit = (): void => {
    const e = editing;
    if (!e || !latest) return;
    const pct = parseRouteText(edit.value);
    if (pct !== null) send(e.ch, e.col, pct);
    edit.value = String(pct ?? stored(e.ch, e.col));
  };
  const deselect = (): void => {
    editing = null;
    ctx.dispatch({ type: "select_route_cell", sel: null });
  };
  /** Up/Down/wheel: one step from the shown value, clamped, the whole row written at once. */
  const step = (ch: number, col: number, dir: 1 | -1): void => {
    const own = editing?.ch === ch && editing.col === col;
    const base = (own ? parseRouteText(edit.value) : null) ?? stored(ch, col);
    const next = Math.min(100, Math.max(0, base + dir));
    if (own) edit.value = String(next);
    send(ch, col, next);
  };
  const wheelDir = (ev: WheelEvent): 1 | -1 | 0 => (ev.deltaY < 0 ? 1 : ev.deltaY > 0 ? -1 : 0);
  const NO_OP_KEYS = new Set(["ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End"]);
  edit.addEventListener("keydown", (ev) => {
    ev.stopPropagation();
    const e = editing;
    if (!e) return;
    if (ev.key === "Enter") {
      commit();
    } else if (ev.key === "Escape") {
      deselect(); // revert without a write
    } else if (ev.key === "ArrowUp" || ev.key === "ArrowDown") {
      ev.preventDefault();
      step(e.ch, e.col, ev.key === "ArrowUp" ? 1 : -1);
    } else if (ev.key === "Tab" || ev.key === "ISO_Left_Tab" || ev.code === "Tab") {
      ev.preventDefault();
      commit();
      const n = ROUTE_ROWS * ROUTE_COLS;
      const i = (e.ch - 1) * ROUTE_COLS + (e.col - 1) + (ev.shiftKey || ev.key === "ISO_Left_Tab" ? -1 : 1);
      const j = (i + n) % n;
      ctx.dispatch({ type: "select_route_cell", sel: { ch: Math.floor(j / ROUTE_COLS) + 1, col: (j % ROUTE_COLS) + 1 } });
    } else if (NO_OP_KEYS.has(ev.key)) {
      ev.preventDefault();
    }
  });
  edit.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const d = wheelDir(ev);
    if (editing && d !== 0) step(editing.ch, editing.col, d);
  });
  edit.addEventListener("blur", () => {
    if (!editing) return;
    commit();
    deselect();
  });
  for (let r = 1; r <= ROUTE_ROWS; r++) {
    const row: HTMLElement[] = [];
    for (let c = 1; c <= ROUTE_COLS; c++) {
      const b = el("div", {
        id: `rt_cell_${r}_${c}`, cls: `rt-cell${c % 2 === 0 ? " right" : ""}${r % 2 === 0 ? " alt" : ""}`, val: true,
        rect: { x: cell0.x + (c - 1) * rep.rt_col_pitch, y: cell0.y + (r - 1) * rep.rt_row_pitch, w: cell0.w, h: cell0.h },
      });
      // keep the focus in the overlay while the click moves it to this cell (no blur, no flicker)
      b.addEventListener("mousedown", (ev) => { if (editing) ev.preventDefault(); });
      b.addEventListener("click", (ev) => {
        ev.stopPropagation();
        if (!latest || latest.connection !== "connected") return;
        // some webviews keep the focus in the overlay on a mousedown over a plain cell: leaving
        // the focused cell still re-sends it, as the original does
        if (editing && (editing.ch !== r || editing.col !== c)) commit();
        ctx.dispatch({ type: "select_route_cell", sel: { ch: r, col: c } });
      });
      b.addEventListener("wheel", (ev) => {
        if (!latest || latest.connection !== "connected") return;
        ev.preventDefault();
        const d = wheelDir(ev);
        if (d !== 0) step(r, c, d);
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
        edit.classList.toggle("right", sel.col % 2 === 0);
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

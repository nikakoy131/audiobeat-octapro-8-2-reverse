// Drop-down list: a head showing the current text, an opaque grey list directly below it when open
// (24 px rows, hover-only highlight; research.md section 1). Keyboard like the original: Up/Down on
// the closed combo pick the previous/next entry at once; with the list open Up/Down/Home/End/PageUp/
// PageDown move an invisible cursor, Return picks it, Escape or a click outside cancels.
import type { Rect } from "../layout";

export interface DropdownItem {
  value: string;
  label: string;
}

export interface DropdownOpts {
  id: string; // data-layout id
  rect: Rect;
  items: DropdownItem[];
  onPick: (value: string) => void;
  cls?: string;
}

export class Dropdown {
  readonly el: HTMLElement;
  private head: HTMLElement;
  private list: HTMLElement;
  private items: DropdownItem[];
  private enabled = true;
  private open_ = false;
  private current = "";
  private cursor = 0;

  constructor(private readonly o: DropdownOpts) {
    this.items = o.items;
    this.el = document.createElement("div");
    this.el.className = `dd ${o.cls ?? ""}`.trim();
    this.el.setAttribute("data-layout", o.id);
    this.el.setAttribute("data-val", "");
    this.el.tabIndex = 0;
    Object.assign(this.el.style, {
      position: "absolute", left: `${o.rect.x}px`, top: `${o.rect.y}px`, width: `${o.rect.w}px`, height: `${o.rect.h}px`,
    });
    this.head = document.createElement("div");
    this.head.className = "dd-head";
    this.head.addEventListener("click", (e) => {
      e.stopPropagation();
      if (!this.enabled) return;
      this.open_ ? this.close() : this.open();
    });
    this.list = document.createElement("div");
    this.list.className = "dd-list";
    this.list.style.display = "none";
    this.el.append(this.head, this.list);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") this.close();
    });
    this.el.addEventListener("keydown", (e) => this.onKey(e));
    document.addEventListener("click", () => this.close());
  }

  /** The text shown (also what the layout dump reports as the value). */
  text(): string {
    return this.head.textContent ?? "";
  }

  isOpen(): boolean {
    return this.open_;
  }

  setEnabled(on: boolean): void {
    this.enabled = on;
    this.el.classList.toggle("disabled", !on);
    if (!on) this.close();
  }

  setItems(items: DropdownItem[]): void {
    this.items = items;
    this.setValue(this.current);
  }

  setValue(value: string, label?: string): void {
    this.current = value;
    const found = this.items.find((i) => i.value === value);
    this.head.textContent = label ?? found?.label ?? "";
    (this.el as HTMLElement & { value?: string }).value = this.head.textContent ?? "";
  }

  private index(): number {
    return Math.max(0, this.items.findIndex((i) => i.value === this.current));
  }

  private onKey(e: KeyboardEvent): void {
    if (!this.enabled || this.items.length === 0) return;
    const last = this.items.length - 1;
    if (!this.open_) {
      if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
      e.preventDefault();
      const i = this.index();
      const to = Math.max(0, Math.min(last, i + (e.key === "ArrowUp" ? -1 : 1)));
      if (to !== i) this.o.onPick(this.items[to].value); // stops at the ends, no wrap
      return;
    }
    switch (e.key) {
      case "ArrowUp": this.cursor = Math.max(0, this.cursor - 1); break;
      case "ArrowDown": this.cursor = Math.min(last, this.cursor + 1); break;
      case "Home": case "PageUp": this.cursor = 0; break;
      case "End": case "PageDown": this.cursor = last; break;
      case "Enter": {
        const pick = this.cursor !== this.index() ? this.items[this.cursor].value : null;
        this.close();
        if (pick !== null) this.o.onPick(pick);
        break;
      }
      case "Escape": this.close(); break;
      default: return;
    }
    e.preventDefault();
  }

  open(): void {
    this.cursor = this.index();
    this.list.replaceChildren(
      ...this.items.map((it) => {
        const d = document.createElement("div");
        d.className = "dd-item"; // no highlight for the current value: only the row under the mouse
        d.textContent = it.label;
        d.addEventListener("click", (e) => {
          e.stopPropagation();
          this.close();
          this.o.onPick(it.value);
        });
        return d;
      }),
    );
    this.list.style.display = "block";
    this.el.classList.add("open");
    this.open_ = true;
  }

  close(): void {
    if (!this.open_) return;
    this.list.style.display = "none";
    this.el.classList.remove("open");
    this.open_ = false;
  }
}

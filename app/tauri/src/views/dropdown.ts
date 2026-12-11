// Drop-down list: a head showing the current text, a short grey list below it when open.
// Escape or a click outside closes it (contracts/mixer-ui.md "Interaction rules").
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

  constructor(private readonly o: DropdownOpts) {
    this.items = o.items;
    this.el = document.createElement("div");
    this.el.className = `dd ${o.cls ?? ""}`.trim();
    this.el.setAttribute("data-layout", o.id);
    this.el.setAttribute("data-val", "");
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

  open(): void {
    this.list.replaceChildren(
      ...this.items.map((it) => {
        const d = document.createElement("div");
        d.className = `dd-item${it.value === this.current ? " sel" : ""}`;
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
    this.open_ = true;
  }

  close(): void {
    if (!this.open_) return;
    this.list.style.display = "none";
    this.open_ = false;
  }
}

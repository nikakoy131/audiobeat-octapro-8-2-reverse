// @vitest-environment happy-dom
import { beforeEach, describe, expect, it } from "vitest";
import { Dropdown } from "../src/views/dropdown";

const items = [{ value: "a", label: "Alpha" }, { value: "b", label: "Beta" }, { value: "c", label: "Gamma" }];

function make(onPick = (_v: string) => {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const dd = new Dropdown({ id: "test_dd", rect: { x: 10, y: 20, w: 90, h: 20 }, items, onPick });
  host.appendChild(dd.el);
  return dd;
}

beforeEach(() => {
  document.body.innerHTML = "";
});

describe("Dropdown", () => {
  it("shows the current label and carries the layout id and rectangle", () => {
    const dd = make();
    dd.setValue("b");
    expect(dd.el.getAttribute("data-layout")).toBe("test_dd");
    expect(dd.el.hasAttribute("data-val")).toBe(true);
    expect(dd.text()).toBe("Beta");
    expect(dd.el.style.left).toBe("10px");
    expect(dd.el.style.width).toBe("90px");
  });
  it("opens on click and lists every entry", () => {
    const dd = make();
    expect(dd.isOpen()).toBe(false);
    (dd.el.querySelector(".dd-head") as HTMLElement).click();
    expect(dd.isOpen()).toBe(true);
    expect([...dd.el.querySelectorAll(".dd-item")].map((e) => e.textContent)).toEqual(["Alpha", "Beta", "Gamma"]);
  });
  it("picks a value and closes", () => {
    const picked: string[] = [];
    const dd = make((v) => picked.push(v));
    (dd.el.querySelector(".dd-head") as HTMLElement).click();
    (dd.el.querySelectorAll(".dd-item")[2] as HTMLElement).click();
    expect(picked).toEqual(["c"]);
    expect(dd.isOpen()).toBe(false);
  });
  it("closes on Escape and on a click outside", () => {
    const dd = make();
    (dd.el.querySelector(".dd-head") as HTMLElement).click();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(dd.isOpen()).toBe(false);
    (dd.el.querySelector(".dd-head") as HTMLElement).click();
    document.body.click();
    expect(dd.isOpen()).toBe(false);
  });
  it("does nothing while disabled", () => {
    const dd = make();
    dd.setEnabled(false);
    (dd.el.querySelector(".dd-head") as HTMLElement).click();
    expect(dd.isOpen()).toBe(false);
  });
  it("can replace its entries (device list)", () => {
    const dd = make();
    dd.setItems([{ value: "0", label: "USB1" }, { value: "1", label: "USB2" }]);
    dd.setValue("1");
    expect(dd.text()).toBe("USB2");
  });
});

describe("Dropdown disabled and action entries (feature 009)", () => {
  const mixed = [
    { value: "u", label: "USB (none found)", disabled: true, title: "No USB amplifier found." },
    { value: "a", label: "Alpha" },
    { value: "act", label: "Bluetooth...", action: true },
  ];
  function build(opts: { onOpen?: () => void; minListW?: number } = {}) {
    const picked: string[] = [];
    const host = document.createElement("div");
    document.body.appendChild(host);
    const dd = new Dropdown({ id: "dd9", rect: { x: 0, y: 0, w: 97, h: 24 }, items: mixed, onPick: (v) => picked.push(v), ...opts });
    host.appendChild(dd.el);
    return { dd, picked };
  }
  const head = (dd: Dropdown) => dd.el.querySelector(".dd-head") as HTMLElement;
  const rows = (dd: Dropdown) => [...dd.el.querySelectorAll(".dd-item")] as HTMLElement[];

  it("a disabled item keeps the list open and picks nothing; it carries class and title", () => {
    const { dd, picked } = build();
    head(dd).click();
    const first = rows(dd)[0];
    expect(first.classList.contains("disabled")).toBe(true);
    expect(first.title).toBe("No USB amplifier found.");
    first.click();
    expect(picked).toEqual([]);
    expect(dd.isOpen()).toBe(true);
    rows(dd)[1].click();
    expect(picked).toEqual(["a"]);
  });
  it("an action item picks and closes", () => {
    const { dd, picked } = build();
    head(dd).click();
    rows(dd)[2].click();
    expect(picked).toEqual(["act"]);
    expect(dd.isOpen()).toBe(false);
  });
  it("closed-combo Up/Down skip disabled and action items", () => {
    const { dd, picked } = build();
    dd.setValue("a");
    dd.el.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown" }));
    dd.el.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp" }));
    expect(picked).toEqual([]);
  });
  it("open-list Enter on a disabled item does nothing", () => {
    const { dd, picked } = build();
    dd.setValue("a");
    head(dd).click();
    dd.el.dispatchEvent(new KeyboardEvent("keydown", { key: "Home" }));
    dd.el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    expect(picked).toEqual([]);
  });
  it("onOpen fires once per open, and a list refilled while open is redrawn", () => {
    let n = 0;
    const { dd } = build({ onOpen: () => { n += 1; } });
    head(dd).click();
    expect(n).toBe(1);
    dd.setItems([{ value: "x", label: "Xray" }]);
    expect(rows(dd).map((r) => r.textContent)).toEqual(["Xray"]);
    expect(n).toBe(1);
    document.body.click();
    head(dd).click();
    expect(n).toBe(2);
  });
  it("applies the minimum list width", () => {
    const { dd } = build({ minListW: 150 });
    head(dd).click();
    expect((dd.el.querySelector(".dd-list") as HTMLElement).style.minWidth).toBe("150px");
  });
});

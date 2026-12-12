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

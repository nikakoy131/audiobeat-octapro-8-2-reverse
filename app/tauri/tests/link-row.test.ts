// @vitest-environment happy-dom
import { describe, expect, it } from "vitest";
import { mountLinkRow } from "../src/views/link-row";
import { connected, mount, q } from "./views-helpers";

const ticked = (m: ReturnType<typeof mount>): number[] =>
  [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].filter((n) => q(m, `link_${n}`).classList.contains("on"));

describe("link row", () => {
  it("ticking adds channels to the selected channel's group, unticking removes them", () => {
    const m = mount(mountLinkRow);
    connected(m);
    q(m, "link_2").click();
    q(m, "link_3").click();
    expect(m.store.state.groups).toEqual([[1, 2, 3]]);
    expect(ticked(m)).toEqual([1, 2, 3]);
    q(m, "link_3").click();
    q(m, "link_2").click();
    expect(m.store.state.groups).toEqual([]);
    expect(ticked(m)).toEqual([1]);
  });
  it("unticking the selected channel's own box dissolves the group; selecting another channel shows its group", () => {
    const m = mount(mountLinkRow);
    connected(m);
    q(m, "link_2").click();
    q(m, "link_3").click();
    q(m, "link_1").click();
    expect(m.store.state.groups).toEqual([]);
    expect(ticked(m)).toEqual([1]);
    q(m, "link_2").click();
    expect(m.store.state.groups).toEqual([[1, 2]]);
    m.store.dispatch({ type: "select_ch", ch: 2 });
    expect(ticked(m)).toEqual([1, 2]);
    m.store.dispatch({ type: "select_ch", ch: 5 });
    expect(ticked(m)).toEqual([5]);
  });
  it("ignores clicks while disconnected", () => {
    const m = mount(mountLinkRow);
    q(m, "link_2").click();
    expect(m.store.state.groups).toEqual([]);
  });
});

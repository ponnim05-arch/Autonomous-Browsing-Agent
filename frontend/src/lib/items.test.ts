import { describe, expect, it } from "vitest";
import { addNewItems } from "./items";

describe("addNewItems", () => {
  const first = { title: "A", price: "£1", url: "https://x.test/a" };
  const second = { title: "B", price: "£2", url: "https://x.test/b" };

  it("does not list an item again when a later step re-sends it", () => {
    expect(addNewItems([first], [first, second])).toEqual([first, second]);
  });

  it("keeps different items that share a page address", () => {
    const other = { ...first, title: "C" };
    expect(addNewItems([first], [other])).toEqual([first, other]);
  });

  it("takes the newer copy of an item, such as an updated cart status", () => {
    const added = { ...first, cart_status: "added" };
    expect(addNewItems([first, second], [added])).toEqual([added, second]);
  });
});

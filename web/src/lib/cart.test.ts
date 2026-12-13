import { describe, expect, it } from "vitest";

import { addToCart } from "./cart";

describe("addToCart", () => {
  it("merges the same article", () => {
    const one = addToCart([], "a", 20) ?? [];
    expect(addToCart(one, "a", 20)).toEqual([{ variant_id: "a", quantity: 2 }]);
  });
  it("refuses to go over the limit", () => {
    expect(addToCart([{ variant_id: "a", quantity: 20 }], "b", 20)).toBeNull();
  });
});

import { describe, expect, it } from "vitest";

import { moveTo } from "@/components/product-photos";

describe("moveTo", () => {
  const photos = ["a", "b", "c", "d"];

  it("drops a photo in first place: it becomes the main photo", () => {
    expect(moveTo(photos, 2, 0)).toEqual(["c", "a", "b", "d"]);
  });

  it("moves the main photo further back", () => {
    expect(moveTo(photos, 0, 3)).toEqual(["b", "c", "d", "a"]);
  });

  it("leaves the list unchanged for a drop in place or a bad index", () => {
    expect(moveTo(photos, 1, 1)).toEqual(photos);
    expect(moveTo(photos, 9, 0)).toEqual(photos);
    expect(photos).toEqual(["a", "b", "c", "d"]); // never mutated
  });
});

import { describe, expect, it } from "vitest";

import {
  buildSlices,
  wholePercents,
  OTHER_COLOR,
  OTHERS,
  SLOTS,
  UNCATEGORIZED,
} from "@/components/category-pie";

const row = (category_id: string | null, on_hand: number) => ({
  category_id,
  on_hand,
  lines: 1,
});
const name = (key: string) => key;

describe("buildSlices", () => {
  it("shares units across categories, uncategorized included", () => {
    const rows = [row("wax", 30), row(null, 10)];
    const slices = buildSlices(rows, rows, name);
    expect(slices.map((s) => [s.key, s.units, s.share])).toEqual([
      ["wax", 30, 0.75],
      [UNCATEGORIZED, 10, 0.25],
    ]);
  });

  it("keeps each category's colour when a filter removes others", () => {
    const baseline = [row("a", 50), row("b", 40), row("c", 30)];
    const all = buildSlices(baseline, baseline, name);
    const filtered = buildSlices(baseline, [row("c", 5)], name);
    expect(filtered[0]!.color).toBe(all.find((s) => s.key === "c")!.color);
  });

  it("folds categories past the seventh slot into Others, never a new hue", () => {
    const baseline = Array.from({ length: 9 }, (_, i) => row(`k${i}`, 100 - i));
    const slices = buildSlices(baseline, baseline, name);
    expect(slices).toHaveLength(SLOTS.length + 1);
    const others = slices.at(-1)!;
    expect([others.key, others.color, others.units]).toEqual([
      OTHERS,
      OTHER_COLOR,
      92 + 93,
    ]);
    expect(new Set(slices.slice(0, -1).map((s) => s.color)).size).toBe(
      SLOTS.length,
    );
  });

  it("ignores empty or negative stock and returns nothing without units", () => {
    expect(buildSlices([row("a", 0)], [row("a", -3)], name)).toEqual([]);
  });

  it("rounds shares to whole percents that sum to 100", () => {
    expect(wholePercents([20 / 32, 12 / 32])).toEqual([63, 37]);
    expect(wholePercents([1 / 3, 1 / 3, 1 / 3]).reduce((a, b) => a + b)).toBe(
      100,
    );
  });
});

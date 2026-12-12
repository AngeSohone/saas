import { describe, expect, it } from "vitest";

import en from "./en";
import fr from "./fr";

const keys = (value: unknown, prefix = ""): string[] =>
  typeof value === "object" && value !== null
    ? Object.entries(value).flatMap(([k, v]) => keys(v, prefix ? `${prefix}.${k}` : k))
    : [prefix];

describe("translations", () => {
  it("english has exactly the french keys", () => {
    expect(keys(en).sort()).toEqual(keys(fr).sort());
  });
});

import { describe, expect, it } from "vitest";

import en from "@/i18n/en";
import fr from "@/i18n/fr";

function keys(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value).flatMap(([k, v]) => keys(v, prefix ? `${prefix}.${k}` : k));
}

describe("translations", () => {
  it("english has exactly the french keys", () => {
    expect(keys(en).sort()).toEqual(keys(fr).sort());
  });

  it("no empty message", () => {
    for (const messages of [fr, en]) {
      const flat = keys(messages);
      for (const key of flat) {
        const value = key.split(".").reduce<unknown>((o, k) => (o as Record<string, unknown>)[k], messages);
        expect(value, key).not.toBe("");
      }
    }
  });
});

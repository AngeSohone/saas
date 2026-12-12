import { describe, expect, it } from "vitest";

import { formatAttributes, parseAttributes, variantLabel } from "@/lib/utils";

describe("attributes", () => {
  it("parses 'k=v, k=v' and formats it back", () => {
    const attrs = parseAttributes(" taille = M , couleur=bleu ,");
    expect(attrs).toEqual({ taille: "M", couleur: "bleu" });
    expect(formatAttributes(attrs)).toBe("taille=M, couleur=bleu");
  });

  it("labels a variant by its attribute values", () => {
    expect(variantLabel("Wax", { taille: "M" })).toContain("Wax");
    expect(variantLabel("Wax", {})).toBe("Wax");
  });
});

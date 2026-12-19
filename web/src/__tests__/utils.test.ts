import { describe, expect, it } from "vitest";

import { formatAttributes, parseAttributes, variantLabel } from "@/lib/utils";
import { videoProblem } from "@/components/product-video";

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

import { attributesKey, combinations, guessType } from "@/lib/product-types";

describe("variant generator", () => {
  it("builds one variant per combination and skips empty axes", () => {
    const combos = combinations({ taille: ["S", "M"], couleur: ["Noir", "Bleu", "Rouge"], matière: [] });
    expect(combos).toHaveLength(6);
    expect(combos).toContainEqual({ taille: "M", couleur: "Bleu" });
    expect(combinations({})).toEqual([{}]);
  });

  it("recognises the same attributes whatever the order or the case", () => {
    expect(attributesKey({ taille: "M", couleur: "Bleu" })).toBe(attributesKey({ Couleur: "bleu", TAILLE: " m " }));
    expect(attributesKey({ taille: "M" })).not.toBe(attributesKey({ taille: "L" }));
  });

  it("opens an existing product on the type that covers its attributes", () => {
    expect(guessType([{ pointure: "42", couleur: "Noir" }])).toBe("shoes");
    expect(guessType([{ taille: "M" }])).toBe("clothing");
    expect(guessType([{ matière: "coton" }])).toBe("other");
    expect(guessType([{}])).toBe("clothing");
  });
});

describe("videoProblem", () => {
  const mp4 = { type: "video/mp4", size: 5 * 1024 * 1024 };
  it("accepts a short MP4 or MOV", () => {
    expect(videoProblem(mp4, 12)).toBeNull();
    expect(videoProblem({ ...mp4, type: "video/quicktime" }, 15.2)).toBeNull();
  });
  it("refuses a long, heavy, unreadable or other file", () => {
    expect(videoProblem(mp4, 30)).toBe("tooLong");
    expect(videoProblem({ ...mp4, size: 41 * 1024 * 1024 }, 5)).toBe("tooBig");
    expect(videoProblem(mp4, null)).toBe("unreadable");
    expect(videoProblem({ ...mp4, type: "video/webm" }, 5)).toBe("wrongType");
  });
});

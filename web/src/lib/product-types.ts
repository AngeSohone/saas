/** Product types: the variant axes each one offers (size, colour…) with their usual values.
 * Attribute keys are stored as data on the variants (same keys as the CSV import), so they stay in French. */

export interface Axis {
  key: string;
  values: string[];
}

export interface ProductType {
  id: string;
  axes: Axis[];
}

const COLOURS = ["Noir", "Blanc", "Rouge", "Bleu", "Vert", "Jaune", "Rose", "Gris", "Marron", "Beige"];
const range = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => String(from + i));

export const PRODUCT_TYPES: ProductType[] = [
  {
    id: "clothing",
    axes: [
      { key: "taille", values: ["XS", "S", "M", "L", "XL", "XXL"] },
      { key: "couleur", values: COLOURS },
    ],
  },
  {
    id: "shoes",
    axes: [
      { key: "pointure", values: range(36, 46) },
      { key: "couleur", values: COLOURS },
    ],
  },
  {
    id: "food",
    axes: [{ key: "poids", values: ["250 g", "500 g", "1 kg", "2 kg", "5 kg"] }],
  },
  {
    id: "beauty",
    axes: [
      { key: "contenance", values: ["50 ml", "100 ml", "250 ml", "500 ml", "1 l"] },
      { key: "teinte", values: [] },
    ],
  },
  {
    id: "electronics",
    axes: [
      { key: "capacité", values: ["64 Go", "128 Go", "256 Go", "512 Go"] },
      { key: "couleur", values: COLOURS },
    ],
  },
  {
    id: "home",
    axes: [
      { key: "dimensions", values: ["Petit", "Moyen", "Grand"] },
      { key: "couleur", values: COLOURS },
    ],
  },
  { id: "other", axes: [] },
];

export const MAX_VARIANTS = 200;

/** Every combination of one value per axis (axes without value are left out). */
export function combinations(selected: Record<string, string[]>): Record<string, string>[] {
  const axes = Object.entries(selected).filter(([, values]) => values.length > 0);
  return axes.reduce<Record<string, string>[]>(
    (acc, [key, values]) => acc.flatMap((base) => values.map((value) => ({ ...base, [key]: value }))),
    [{}],
  );
}

/** The same set of attributes, whatever the order or the case of the keys. */
export function attributesKey(attributes: Record<string, string>): string {
  return JSON.stringify(
    Object.entries(attributes)
      .map(([k, v]) => [k.trim().toLowerCase(), v.trim().toLowerCase()])
      .sort(([a], [b]) => String(a).localeCompare(String(b))),
  );
}

/** The type whose axes cover the attributes already on a product (so editing opens on the right one). */
export function guessType(variantAttributes: Record<string, string>[]): string {
  const used = new Set(variantAttributes.flatMap((a) => Object.keys(a)));
  if (used.size === 0) return "clothing";
  const match = PRODUCT_TYPES.find((t) => t.axes.length > 0 && [...used].every((k) => t.axes.some((a) => a.key === k)));
  return match?.id ?? "other";
}

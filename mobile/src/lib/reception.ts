import type { Product, Supply, Variant } from "@gnango/api-client";

/** Quantity counted per supply line id. */
export type Counts = Readonly<Record<string, number>>;

export type ScanResult =
  | { kind: "added"; lineId: string; label: string; count: number; remaining: number }
  | { kind: "full"; label: string }
  | { kind: "notInSupply" };

/** The variant a scanned code designates: SKU (case-insensitive), barcode or QR content. */
export function variantForCode(product: Product, code: string): Variant | undefined {
  const exact = code.trim();
  const lower = exact.toLowerCase();
  return product.variants.find((v) => v.sku.toLowerCase() === lower || v.barcode === exact || v.qr_code === exact);
}

/** One more unit of `variantId`, on the first line of the supply that still expects it. */
export function applyScan(supply: Supply, counts: Counts, variantId: string): { counts: Counts; result: ScanResult } {
  const lines = supply.lines.filter((l) => l.variant_id === variantId);
  if (lines.length === 0) return { counts, result: { kind: "notInSupply" } };
  const line = lines.find((l) => (counts[l.id] ?? 0) < l.remaining);
  if (!line) return { counts, result: { kind: "full", label: lines[0]!.label } };
  const count = (counts[line.id] ?? 0) + 1;
  return {
    counts: { ...counts, [line.id]: count },
    result: { kind: "added", lineId: line.id, label: line.label, count, remaining: line.remaining },
  };
}

/** Typed or stepped quantity, kept between 0 and what the line still expects. */
export function setCount(supply: Supply, counts: Counts, lineId: string, value: number): Counts {
  const line = supply.lines.find((l) => l.id === lineId);
  if (!line) return counts;
  const quantity = Number.isFinite(value) ? Math.max(0, Math.min(Math.trunc(value), line.remaining)) : 0;
  return { ...counts, [lineId]: quantity };
}

export function everything(supply: Supply): Counts {
  return Object.fromEntries(supply.lines.filter((l) => l.remaining > 0).map((l) => [l.id, l.remaining]));
}

/** Body of POST /receive: `lines` omitted when everything still expected arrived. */
export function receptionBody(supply: Supply, counts: Counts): { lines?: { line_id: string; quantity: number }[]; total: number } {
  const open = supply.lines.filter((l) => l.remaining > 0);
  const lines = open.map((l) => ({ line_id: l.id, quantity: Math.min(counts[l.id] ?? 0, l.remaining) }));
  const total = lines.reduce((sum, l) => sum + l.quantity, 0);
  const complete = open.length > 0 && lines.every((l, i) => l.quantity === open[i]!.remaining);
  return complete ? { total } : { lines: lines.filter((l) => l.quantity > 0), total };
}

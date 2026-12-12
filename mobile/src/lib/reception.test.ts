import type { Product, Supply } from "@gnango/api-client";
import { describe, expect, it } from "vitest";

import { applyScan, everything, receptionBody, setCount, variantForCode } from "./reception";

const money = { amount: 1000, currency: "XOF" as const };
const line = (id: string, variant_id: string, ordered: number, received = 0) => ({
  id, variant_id, label: `Article ${id}`, quantity_ordered: ordered, quantity_received: received, quantity_returned: 0,
  remaining: ordered - received, unit_cost: money,
});
const supply = (lines: ReturnType<typeof line>[]): Supply => ({
  id: "s1", status: "ordered", currency: "XOF", provider_id: null, reference: null, notes: null, lines,
  subtotal: money, fees: money, discount: money, total: money, location_id: null, received_at: null, version: 1,
});

describe("variantForCode", () => {
  const product = {
    variants: [
      { id: "v1", sku: "WAX-001", barcode: "6191234567897", qr_code: null },
      { id: "v2", sku: "WAX-002", barcode: null, qr_code: "https://diallo.sn/p/42" },
    ],
  } as unknown as Product;

  it("matches SKU case-insensitively, barcode and QR content exactly", () => {
    expect(variantForCode(product, " wax-001 ")?.id).toBe("v1");
    expect(variantForCode(product, "6191234567897")?.id).toBe("v1");
    expect(variantForCode(product, "https://diallo.sn/p/42")?.id).toBe("v2");
    expect(variantForCode(product, "nothing")).toBeUndefined();
  });
});

describe("applyScan", () => {
  it("counts each scan on the line that still expects the variant", () => {
    const s = supply([line("l1", "v1", 2), line("l2", "v2", 1)]);
    let counts = {};
    ({ counts } = applyScan(s, counts, "v1"));
    const second = applyScan(s, counts, "v1");
    expect(second.result).toMatchObject({ kind: "added", lineId: "l1", count: 2, remaining: 2 });
    expect(applyScan(s, second.counts, "v1").result.kind).toBe("full");
    expect(applyScan(s, second.counts, "v9").result.kind).toBe("notInSupply");
  });

  it("only counts what is still expected after a partial reception", () => {
    const s = supply([line("l1", "v1", 5, 4)]);
    const { counts } = applyScan(s, {}, "v1");
    expect(applyScan(s, counts, "v1").result.kind).toBe("full");
  });
});

describe("receptionBody", () => {
  const s = supply([line("l1", "v1", 3), line("l2", "v2", 2), line("l3", "v3", 1, 1)]);

  it("omits lines when everything arrived", () => {
    expect(receptionBody(s, everything(s))).toEqual({ total: 5 });
  });

  it("sends only counted lines for a partial reception", () => {
    expect(receptionBody(s, { l1: 2 })).toEqual({ lines: [{ line_id: "l1", quantity: 2 }], total: 2 });
  });

  it("clamps typed quantities", () => {
    expect(setCount(s, {}, "l1", 99)).toEqual({ l1: 3 });
    expect(setCount(s, {}, "l1", -4)).toEqual({ l1: 0 });
    expect(setCount(s, {}, "l1", Number.NaN)).toEqual({ l1: 0 });
  });
});

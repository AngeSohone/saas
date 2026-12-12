import type { PublicOrder } from "@gnango/api-client";
import { describe, expect, it } from "vitest";

import { waNumber } from "@/components/new-sale";
import { pollEvery } from "@/lib/sales-queries";
import { formatCountdown } from "@/pages/public/order";

const order = (status: PublicOrder["status"], payment?: "pending" | "failed") =>
  ({
    status,
    payment: payment ? { status: payment } : null,
  }) as unknown as PublicOrder;

describe("formatCountdown", () => {
  it("counts down from the server's seconds, whatever the phone clock says", () => {
    expect(formatCountdown(1200, 0)).toBe("20:00");
    expect(formatCountdown(1200, 61_500)).toBe("18:58");
  });
  it("stops at zero", () => {
    expect(formatCountdown(5, 10_000)).toBe("0:00");
  });
});

describe("pollEvery", () => {
  it("polls fast while the stock is being reserved, then slower", () => {
    expect(pollEvery(order("placed"))).toBe(1000);
    expect(pollEvery(order("awaiting_payment", "pending"))).toBe(2000);
    expect(pollEvery(order("awaiting_payment"))).toBe(10000);
  });
  it("stops once the order is settled", () => {
    for (const s of ["paid", "out_of_stock", "expired", "cancelled"] as const)
      expect(pollEvery(order(s))).toBe(false);
    expect(pollEvery(undefined)).toBe(false);
  });
});

describe("waNumber", () => {
  it("keeps only the digits wa.me expects", () => {
    expect(waNumber("+225 07 08 09 10 11")).toBe("2250708091011");
  });
});

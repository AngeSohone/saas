import { describe, expect, it } from "vitest";

import { allowedCurrencies, marketFor } from "./markets";
import { amountToInput, formatMoney, parseAmount } from "./money";
import { ApiError } from "./problem";
import { newTraceparent, newUuid } from "./ids";

const nbsp = (s: string) => s.replace(/[  ]/g, " ");

describe("money", () => {
  it("formats with the currency exponent", () => {
    expect(nbsp(formatMoney({ amount: 25000, currency: "XOF" }))).toBe("25 000 F CFA");
    expect(nbsp(formatMoney({ amount: 1250, currency: "EUR" }))).toBe("12,50 €");
    expect(formatMoney({ amount: 1250, currency: "USD" }, "en-US")).toBe("$12.50");
    expect(formatMoney(null)).toBe("—");
  });

  it("parses what people type into minor units", () => {
    expect(parseAmount("25 000", "XOF")).toBe(25000);
    expect(parseAmount("25 000 FCFA", "XOF")).toBe(25000);
    expect(parseAmount("12,5", "EUR")).toBe(1250);
    expect(parseAmount("12.50 €", "EUR")).toBe(1250);
    expect(parseAmount("12,505", "EUR")).toBeNull();
    expect(parseAmount("12,5", "XOF")).toBeNull();
    expect(parseAmount("-3", "XOF")).toBeNull();
    expect(parseAmount("", "XOF")).toBeNull();
    expect(amountToInput(1250, "EUR")).toBe("12,50");
    expect(amountToInput(25000, "XOF")).toBe("25000");
  });
});

describe("markets", () => {
  it("routes countries like the backend", () => {
    expect(marketFor("ci")).toBe("uemoa");
    expect(marketFor("BJ")).toBe("uemoa");
    expect(allowedCurrencies(marketFor("SN"))).toEqual(["XOF"]);
    expect(allowedCurrencies(marketFor("FR"))).toEqual(["EUR", "USD"]);
    expect(allowedCurrencies(marketFor("US"))).toEqual(["USD", "EUR"]);
  });
});

describe("problem", () => {
  it("exposes code and field errors", () => {
    const error = ApiError.from(422, {
      title: "Validation failed", status: 422, code: "VALIDATION_FAILED",
      errors: [{ field: "body.variants.0.sku", message: "too long", type: "string_too_long" }],
    });
    expect(error.code).toBe("VALIDATION_FAILED");
    expect(error.fieldErrors()).toEqual({ "variants.0.sku": "too long" });
    expect(ApiError.from(502, "Bad gateway").message).toBe("Bad gateway");
  });
});

describe("ids", () => {
  it("makes v4 uuids and W3C traceparents", () => {
    expect(newUuid()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    expect(newTraceparent()).toMatch(/^00-[0-9a-f]{32}-[0-9a-f]{16}-01$/);
  });
});

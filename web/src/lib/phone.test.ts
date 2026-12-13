import { describe, expect, it } from "vitest";

import { countryOf, isMobile, toE164 } from "./phone";

describe("mobile numbers", () => {
  it("takes the French mobile with or without its trunk 0", () => {
    const fr = countryOf("FR");
    expect(toE164(fr, "06 12 34 56 78")).toBe("+33612345678");
    expect(toE164(fr, "6 12 34 56 78")).toBe("+33612345678");
    expect(toE164(fr, "+33 6 12 34 56 78")).toBe("+33612345678");
    expect(toE164(fr, "0033612345678")).toBe("+33612345678");
  });

  it("keeps the 0 of an Ivorian number: it is part of the 10 digits", () => {
    const ci = countryOf("CI");
    expect(toE164(ci, "07 07 16 24 44")).toBe("+2250707162444");
    expect(isMobile(ci, "7 07 16 24 44")).toBe(false);
  });

  it("refuses a landline, a short or a mistyped number", () => {
    expect(isMobile(countryOf("FR"), "01 23 45 67 89")).toBe(false); // landline
    expect(isMobile(countryOf("FR"), "06 12 34")).toBe(false);
    expect(isMobile(countryOf("SN"), "77 123 45 6")).toBe(false);
    expect(isMobile(countryOf("SN"), "77 123 45 67")).toBe(true);
    expect(toE164(countryOf("SN"), "abc")).toBe("");
  });

  it("falls back to Côte d'Ivoire for an unknown country", () => {
    expect(countryOf("ZZ").dial).toBe("225");
    expect(countryOf(null).iso).toBe("CI");
  });
});

import type { Currency } from "./money";

/** Mirror of gnango_kernel.markets (ADR-0010): the shop's country decides currency and payments. */
export type Market = "uemoa" | "europe" | "rest_of_world";

/** The eight WAEMU members (XOF, BCEAO SPI). */
export const UEMOA_COUNTRIES = ["BJ", "BF", "CI", "GW", "ML", "NE", "SN", "TG"] as const;
const EUROPE = new Set([
  "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT",
  "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO", "CH", "GB", "MC", "AD", "SM",
]);

export function marketFor(country: string): Market {
  const code = country.trim().toUpperCase();
  if ((UEMOA_COUNTRIES as readonly string[]).includes(code)) return "uemoa";
  if (EUROPE.has(code)) return "europe";
  return "rest_of_world";
}

export function allowedCurrencies(market: Market): Currency[] {
  if (market === "uemoa") return ["XOF"];
  if (market === "europe") return ["EUR", "USD"];
  return ["USD", "EUR"];
}

/** Countries offered first in country pickers (launch market, then main diaspora markets); the full list,
 * with the currency and VAT each implies, comes from `GET /api/v1/meta/countries`. */
export const FEATURED_COUNTRIES = ["CI", "SN", "ML", "BF", "TG", "BJ", "NE", "FR", "BE", "CH", "US", "CA"] as const;

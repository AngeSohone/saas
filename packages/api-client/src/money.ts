/** Money in minor units (ADR-0004): XOF has no decimals, EUR and USD have 2. */
export type Currency = "XOF" | "EUR" | "USD";

export interface Money {
  amount: number;
  currency: Currency;
}

export const CURRENCIES: readonly Currency[] = ["XOF", "EUR", "USD"];
export const EXPONENT: Record<Currency, number> = { XOF: 0, EUR: 2, USD: 2 };

export function toMajor(amount: number, currency: Currency): number {
  return amount / 10 ** EXPONENT[currency];
}

export function formatMoney(money: Money | null | undefined, locale = "fr-FR"): string {
  if (!money) return "—";
  const digits = EXPONENT[money.currency];
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency: money.currency,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(toMajor(money.amount, money.currency));
}

/**
 * Parse what a person types ("25 000", "12,50", "12.5") into minor units.
 * Returns null when it is not a non-negative amount with at most the currency's decimals.
 */
export function parseAmount(input: string, currency: Currency): number | null {
  const cleaned = input.replace(/[\s  ]/g, "").replace(/(F?CFA|€|\$|XOF|EUR|USD)/gi, "");
  if (!cleaned) return null;
  const normalised = cleaned.replace(",", ".");
  if (!/^\d+(\.\d*)?$/.test(normalised)) return null;
  const [whole = "0", fraction = ""] = normalised.split(".");
  const digits = EXPONENT[currency];
  if (fraction.length > digits) return null;
  return Number(whole) * 10 ** digits + Number(fraction.padEnd(digits, "0") || "0");
}

/** Minor units -> text for an input field ("12,50"; "25000" for XOF). */
export function amountToInput(amount: number | null | undefined, currency: Currency): string {
  if (amount === null || amount === undefined) return "";
  const digits = EXPONENT[currency];
  if (digits === 0) return String(amount);
  return (amount / 10 ** digits).toFixed(digits).replace(".", ",");
}

/**
 * Mobile numbers, typed as a country code (the "indicatif") and the national number. The check is a format
 * check (right length, a mobile prefix): it stops typos before the form is sent, it cannot tell that the
 * line exists. The server checks again and is the authority.
 */
export interface Country {
  iso: string;
  dial: string;
  /** a leading 0 written locally that is not part of the international number (06… in France) */
  trunk0: boolean;
  /** the national number, without the trunk 0, as digits only */
  mobile: RegExp;
}

export const COUNTRIES: Country[] = [
  { iso: "CI", dial: "225", trunk0: false, mobile: /^(01|05|07)\d{8}$/ },
  { iso: "SN", dial: "221", trunk0: false, mobile: /^7[0-8]\d{7}$/ },
  { iso: "ML", dial: "223", trunk0: false, mobile: /^[67]\d{7}$/ },
  { iso: "BF", dial: "226", trunk0: false, mobile: /^[567]\d{7}$/ },
  { iso: "TG", dial: "228", trunk0: false, mobile: /^[79]\d{7}$/ },
  { iso: "BJ", dial: "229", trunk0: false, mobile: /^01\d{8}$/ },
  { iso: "NE", dial: "227", trunk0: false, mobile: /^9\d{7}$/ },
  { iso: "GW", dial: "245", trunk0: false, mobile: /^9\d{6,8}$/ },
  { iso: "GN", dial: "224", trunk0: false, mobile: /^6\d{8}$/ },
  { iso: "CM", dial: "237", trunk0: false, mobile: /^6\d{8}$/ },
  { iso: "MA", dial: "212", trunk0: true, mobile: /^[67]\d{8}$/ },
  { iso: "FR", dial: "33", trunk0: true, mobile: /^[67]\d{8}$/ },
  { iso: "BE", dial: "32", trunk0: true, mobile: /^4\d{8}$/ },
  { iso: "CH", dial: "41", trunk0: true, mobile: /^7[5-9]\d{7}$/ },
  { iso: "LU", dial: "352", trunk0: false, mobile: /^6\d{8}$/ },
  { iso: "DE", dial: "49", trunk0: true, mobile: /^1[5-7]\d{8,9}$/ },
  { iso: "ES", dial: "34", trunk0: false, mobile: /^[67]\d{8}$/ },
  { iso: "IT", dial: "39", trunk0: false, mobile: /^3\d{8,9}$/ },
  { iso: "PT", dial: "351", trunk0: false, mobile: /^9[1236]\d{7}$/ },
  { iso: "GB", dial: "44", trunk0: true, mobile: /^7\d{9}$/ },
  { iso: "US", dial: "1", trunk0: false, mobile: /^[2-9]\d{9}$/ },
  { iso: "CA", dial: "1", trunk0: false, mobile: /^[2-9]\d{9}$/ },
];

/** Shops here send their order emails: the customer's address is asked (the server decides in the end). */
export const EUROPE = new Set([
  "FR",
  "BE",
  "CH",
  "LU",
  "DE",
  "ES",
  "IT",
  "PT",
  "GB",
]);

/** A usable address: something@something.tld (the server checks again). */
export const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export const DEFAULT_COUNTRY = "CI";

export function countryOf(iso: string | null | undefined): Country {
  return (
    COUNTRIES.find((c) => c.iso === (iso ?? "").toUpperCase()) ??
    COUNTRIES.find((c) => c.iso === DEFAULT_COUNTRY)!
  );
}

/** What the person typed, as the digits of the national number (without a trunk 0 and without the code). */
export function nationalDigits(country: Country, typed: string): string {
  let digits = typed.replace(/\D/g, "");
  const international = /^\s*(\+|00)/.test(typed);
  if (typed.trim().startsWith("00")) digits = digits.slice(2);
  if (international && digits.startsWith(country.dial))
    digits = digits.slice(country.dial.length);
  if (country.trunk0 && digits.startsWith("0")) digits = digits.slice(1);
  return digits;
}

export function isMobile(country: Country, typed: string): boolean {
  return country.mobile.test(nationalDigits(country, typed));
}

/** `+33612345678`, or "" while the number is not a valid mobile. */
export function toE164(country: Country, typed: string): string {
  return isMobile(country, typed)
    ? `+${country.dial}${nationalDigits(country, typed)}`
    : "";
}

export function flag(iso: string): string {
  return String.fromCodePoint(
    ...[...iso.toUpperCase()].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65),
  );
}

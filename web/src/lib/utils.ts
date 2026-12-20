import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export function formatDate(iso: string | null | undefined, locale: string): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(iso));
}

export function formatDateTime(iso: string | null | undefined, locale: string): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat(locale, { dateStyle: "short", timeStyle: "short" }).format(new Date(iso));
}

/** "taille=M, couleur=bleu" <-> {taille: "M", couleur: "bleu"} */
export function parseAttributes(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const part of text.split(/[,;]/)) {
    const [key, ...rest] = part.split("=");
    const k = key?.trim().toLowerCase();
    const v = rest.join("=").trim();
    if (k && v) out[k] = v;
  }
  return out;
}

export function formatAttributes(attributes: Record<string, string>): string {
  return Object.entries(attributes).map(([k, v]) => `${k}=${v}`).join(", ");
}

/** The variant as the customer reads it: its name when it has one, else its attributes. */
export function variantName(variant: { title?: string | null; attributes: Record<string, string>; sku?: string }): string {
  return variant.title?.trim() || Object.values(variant.attributes).filter(Boolean).join(" / ") || variant.sku || "";
}

export function variantLabel(productName: string, attributes: Record<string, string>, title?: string | null): string {
  if (title?.trim()) return `${productName} · ${title.trim()}`;
  const values = Object.values(attributes).filter(Boolean);
  return values.length ? `${productName} · ${values.join(" · ")}` : productName;
}

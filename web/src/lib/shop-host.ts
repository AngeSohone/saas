import { config } from "@/config";

/** Names the platform uses itself: never a shop's address. */
const PLATFORM_HOSTS = new Set(["www", "app", "api", "auth"]);

/**
 * The shop whose subdomain this host is (`awa.gnango.com` → `awa`), or null on the app's own host, on an
 * unrelated host, or when subdomains are not configured (`VITE_SHOP_DOMAIN`).
 */
export function shopSlugFromHost(
  hostname: string,
  domain: string,
): string | null {
  const base = domain
    .trim()
    .replace(/^\.+|\.+$/g, "")
    .toLowerCase();
  const host = hostname.trim().toLowerCase();
  if (!base || !host.endsWith(`.${base}`)) return null;
  const label = host.slice(0, -(base.length + 1));
  if (!label || label.includes(".") || PLATFORM_HOSTS.has(label)) return null;
  return label;
}

/** The slug of the subdomain the browser is on right now, if any. */
export const hostShopSlug = shopSlugFromHost(
  window.location.hostname,
  config.shopDomain,
);

/** The public address of a shop (`https://awa.gnango.com`), or null when subdomains are not configured. */
export function shopUrl(slug: string): string | null {
  if (!config.shopDomain || !slug) return null;
  const { protocol, port } = window.location;
  return `${protocol}//${slug}.${config.shopDomain}${port ? `:${port}` : ""}`;
}

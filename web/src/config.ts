const env = import.meta.env;

export type SsoProvider = "google" | "yahoo";

export const config = {
  oidcAuthority: env.VITE_OIDC_AUTHORITY ?? "http://localhost:8080/realms/gnango",
  oidcClientId: env.VITE_OIDC_CLIENT_ID ?? "gnango-web",
  // "Continue with…" buttons: the identity providers switched on in Keycloak (scripts/keycloak_sso.py), e.g. "google,yahoo"
  ssoProviders: String(env.VITE_SSO_PROVIDERS ?? "")
    .split(",")
    .map((p) => p.trim())
    .filter((p): p is SsoProvider => p === "google" || p === "yahoo"),
  apiBaseUrl: env.VITE_API_BASE_URL ?? "",
  // per-shop subdomains: `<slug>.<shopDomain>` opens the shop's catalogue (dev: "localhost"). Empty: off.
  shopDomain: env.VITE_SHOP_DOMAIN ?? "",
  sendGatewayHeaders: (env.VITE_SEND_GATEWAY_HEADERS ?? (env.DEV ? "true" : "false")) === "true",
} as const;

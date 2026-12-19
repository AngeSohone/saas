const env = import.meta.env;

export const config = {
  oidcAuthority: env.VITE_OIDC_AUTHORITY ?? "http://localhost:8080/realms/gnango",
  oidcClientId: env.VITE_OIDC_CLIENT_ID ?? "gnango-web",
  apiBaseUrl: env.VITE_API_BASE_URL ?? "",
  // per-shop subdomains: `<slug>.<shopDomain>` opens the shop's catalogue (dev: "localhost"). Empty: off.
  shopDomain: env.VITE_SHOP_DOMAIN ?? "",
  sendGatewayHeaders: (env.VITE_SEND_GATEWAY_HEADERS ?? (env.DEV ? "true" : "false")) === "true",
} as const;

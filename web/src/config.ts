const env = import.meta.env;

export const config = {
  oidcAuthority: env.VITE_OIDC_AUTHORITY ?? "http://localhost:8080/realms/gnango",
  oidcClientId: env.VITE_OIDC_CLIENT_ID ?? "gnango-web",
  apiBaseUrl: env.VITE_API_BASE_URL ?? "",
  // per-shop subdomains: `<slug>.<shopDomain>` opens the shop's catalogue (dev: "localhost"). Empty: off.
  shopDomain: env.VITE_SHOP_DOMAIN ?? "",
  // the public /portfolio page: the name shown and the contact address (empty email: a note replaces the button)
  portfolioName: env.VITE_PORTFOLIO_NAME ?? "Ange SOHONE",
  // Calendly link of the portfolio's "book a call" section (empty: the section is hidden)
  portfolioCalendly: env.VITE_PORTFOLIO_CALENDLY_URL ?? "",
  portfolioEmail: env.VITE_PORTFOLIO_EMAIL ?? "me@gnango.com",
  sendGatewayHeaders: (env.VITE_SEND_GATEWAY_HEADERS ?? (env.DEV ? "true" : "false")) === "true",
} as const;

const env = import.meta.env;

export const config = {
  oidcAuthority: env.VITE_OIDC_AUTHORITY ?? "http://localhost:8080/realms/gnango",
  oidcClientId: env.VITE_OIDC_CLIENT_ID ?? "gnango-web",
  apiBaseUrl: env.VITE_API_BASE_URL ?? "",
  sendGatewayHeaders: (env.VITE_SEND_GATEWAY_HEADERS ?? (env.DEV ? "true" : "false")) === "true",
} as const;

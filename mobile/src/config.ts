// Expo inlines EXPO_PUBLIC_* only when read as `process.env.EXPO_PUBLIC_X` literally.
export const config = {
  apiUrl: process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:5173",
  /** Web app (billing and the admin console live there). */
  webUrl: process.env.EXPO_PUBLIC_WEB_URL ?? "http://localhost:5173",
  oidcIssuer: process.env.EXPO_PUBLIC_OIDC_ISSUER ?? "http://localhost:8080/realms/gnango",
  oidcClientId: process.env.EXPO_PUBLIC_OIDC_CLIENT_ID ?? "gnango-mobile",
  sendGatewayHeaders: (process.env.EXPO_PUBLIC_SEND_GATEWAY_HEADERS ?? (__DEV__ ? "true" : "false")) === "true",
} as const;

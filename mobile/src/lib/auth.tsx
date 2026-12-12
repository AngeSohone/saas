import * as AuthSession from "expo-auth-session";
import * as SecureStore from "expo-secure-store";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { config } from "@/config";

/**
 * Keycloak sign-in (authorization code + PKCE, client `gnango-mobile`). The access token stays in
 * memory; the refresh token is kept in the OS keychain/keystore (expo-secure-store) so the app opens
 * signed in. Refreshes are single-flight: parallel API calls share one refresh.
 */
const REFRESH_KEY = "gnango.refreshToken";
export const SCOPES = ["openid", "profile", "email", "offline_access"];

let tokens: AuthSession.TokenResponse | null = null;
let discovery: AuthSession.DiscoveryDocument | null = null;
let refreshing: Promise<string | null> | null = null;
let onSignedOut: (() => void) | null = null;

async function getDiscovery(): Promise<AuthSession.DiscoveryDocument> {
  discovery ??= await AuthSession.fetchDiscoveryAsync(config.oidcIssuer);
  return discovery;
}

async function keep(next: AuthSession.TokenResponse, previousRefresh?: string | null) {
  const refreshToken = next.refreshToken ?? previousRefresh ?? undefined;
  tokens = new AuthSession.TokenResponse({ ...next.getRequestConfig(), refreshToken });
  if (refreshToken) await SecureStore.setItemAsync(REFRESH_KEY, refreshToken);
}

async function forget() {
  tokens = null;
  await SecureStore.deleteItemAsync(REFRESH_KEY);
  onSignedOut?.();
}

/** Current access token, refreshed when it is about to expire; null when signed out. */
export async function getAccessToken(): Promise<string | null> {
  if (tokens && !tokens.shouldRefresh()) return tokens.accessToken;
  return refresh();
}

export function refresh(): Promise<string | null> {
  refreshing ??= (async () => {
    const refreshToken = tokens?.refreshToken ?? (await SecureStore.getItemAsync(REFRESH_KEY));
    if (!refreshToken) return null;
    try {
      const next = await AuthSession.refreshAsync({ clientId: config.oidcClientId, refreshToken }, await getDiscovery());
      await keep(next, refreshToken);
      return next.accessToken;
    } catch (error) {
      // a rejected grant means the session is over; a network error keeps the stored token for later
      if (error instanceof AuthSession.TokenError && error.code === "invalid_grant") await forget();
      return null;
    }
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

interface AuthState {
  status: "loading" | "signedOut" | "signedIn";
  completeSignIn: (params: { code: string; codeVerifier: string; redirectUri: string }) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthState["status"]>("loading");

  useEffect(() => {
    onSignedOut = () => setStatus("signedOut");
    void refresh().then((token) => setStatus(token ? "signedIn" : "signedOut"));
    return () => {
      onSignedOut = null;
    };
  }, []);

  const completeSignIn = useCallback<AuthState["completeSignIn"]>(async ({ code, codeVerifier, redirectUri }) => {
    const next = await AuthSession.exchangeCodeAsync(
      { clientId: config.oidcClientId, code, redirectUri, extraParams: { code_verifier: codeVerifier } },
      await getDiscovery(),
    );
    await keep(next);
    setStatus("signedIn");
  }, []);

  const logout = useCallback(async () => {
    const refreshToken = tokens?.refreshToken;
    if (refreshToken) {
      // best effort: ends the Keycloak session so the next sign-in asks again
      await AuthSession.revokeAsync(
        { token: refreshToken, tokenTypeHint: AuthSession.TokenTypeHint.RefreshToken, clientId: config.oidcClientId },
        await getDiscovery(),
      ).catch(() => undefined);
    }
    await forget();
  }, []);

  const value = useMemo(() => ({ status, completeSignIn, logout }), [status, completeSignIn, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}

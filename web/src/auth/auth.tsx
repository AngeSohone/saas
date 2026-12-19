import { InMemoryWebStorage, type User, UserManager, WebStorageStateStore } from "oidc-client-ts";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { config } from "@/config";

/**
 * OpenID Connect (authorization code + PKCE) against Keycloak. Tokens live in memory only
 * (docs/architecture/security.md); after a reload, Keycloak's session cookie signs the user back in
 * with one redirect. Refresh tokens rotate silently while the tab is open.
 */
export const userManager = new UserManager({
  authority: config.oidcAuthority,
  client_id: config.oidcClientId,
  redirect_uri: `${window.location.origin}/auth/callback`,
  post_logout_redirect_uri: `${window.location.origin}/`,
  response_type: "code",
  scope: "openid profile email",
  automaticSilentRenew: true,
  userStore: new WebStorageStateStore({ store: new InMemoryWebStorage() }),
});

const SIGNED_IN_FLAG = "gnango.signedIn";
const RETURN_TO = "gnango.returnTo";

let currentUser: User | null = null;

/** Why the last sign-in failed, in words the login page can explain. */
export type AuthErrorKind = "denied" | "unreachable" | "expired" | "failed";
let callbackError: AuthErrorKind | null = null;

export function authErrorKind(error: unknown): AuthErrorKind {
  const e = error as { error?: string; message?: string } | null;
  if (e?.error === "access_denied" || e?.error === "login_required") return "denied";
  if (error instanceof TypeError || /fetch|network|load/i.test(e?.message ?? "")) return "unreachable";
  if (/state|expired|code not valid|invalid_grant/i.test(`${e?.error ?? ""} ${e?.message ?? ""}`)) return "expired";
  return "failed";
}
let restoring: Promise<User | null> | null = null;

/**
 * Finish the OIDC callback, or reuse the in-memory user, or (reload of a signed-in tab) redirect to
 * Keycloak, whose session answers without a form. Memoized: an authorization code can be exchanged only
 * once, and React StrictMode runs effects twice.
 */
function restoreSession(): Promise<User | null> {
  restoring ??= (async () => {
    if (window.location.pathname === "/auth/callback") {
      try {
        const u = await userManager.signinRedirectCallback();
        sessionStorage.setItem(SIGNED_IN_FLAG, "1");
        const returnTo = sessionStorage.getItem(RETURN_TO) || "/";
        sessionStorage.removeItem(RETURN_TO);
        window.history.replaceState({}, "", returnTo);
        return u;
      } catch (error) {
        callbackError = authErrorKind(error);
        window.history.replaceState({}, "", "/");
        return null;
      }
    }
    const existing = await userManager.getUser();
    if (existing && !existing.expired) return existing;
    if (sessionStorage.getItem(SIGNED_IN_FLAG)) {
      sessionStorage.setItem(RETURN_TO, window.location.pathname + window.location.search);
      await userManager.signinRedirect();
      return new Promise<never>(() => undefined); // leaving the page
    }
    return null;
  })();
  return restoring;
}

/** Used by the API client: always the latest (possibly renewed) access token. */
export async function getAccessToken(): Promise<string | null> {
  if (currentUser && !currentUser.expired) return currentUser.access_token;
  const user = await userManager.getUser();
  return user && !user.expired ? user.access_token : null;
}

interface AuthState {
  status: "loading" | "signedOut" | "signedIn";
  user: User | null;
  login: (options?: { idpHint?: "google" | "yahoo"; returnTo?: string }) => Promise<void>;
  logout: () => Promise<void>;
  /** The last sign-in failure (callback refused, Keycloak unreachable…), cleared by `login`. */
  error: AuthErrorKind | null;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<AuthState["status"]>("loading");
  const [error, setError] = useState<AuthErrorKind | null>(null);

  useEffect(() => {
    const onLoaded = (u: User) => {
      currentUser = u;
      setUser(u);
      setStatus("signedIn");
    };
    const onUnloaded = () => {
      currentUser = null;
      setUser(null);
      setStatus("signedOut");
    };
    userManager.events.addUserLoaded(onLoaded);
    userManager.events.addUserUnloaded(onUnloaded);
    userManager.events.addSilentRenewError(() => void userManager.removeUser());

    void restoreSession()
      .then((u) => (u ? onLoaded(u) : onUnloaded()))
      .catch((e: unknown) => {
        setError(authErrorKind(e));
        onUnloaded();
      })
      .finally(() => callbackError && setError(callbackError));

    return () => {
      userManager.events.removeUserLoaded(onLoaded);
      userManager.events.removeUserUnloaded(onUnloaded);
    };
  }, []);

  const login = useCallback<AuthState["login"]>(async (options) => {
    sessionStorage.setItem(RETURN_TO, options?.returnTo ?? window.location.pathname + window.location.search);
    setError(null);
    callbackError = null;
    try {
      await userManager.signinRedirect({
        extraQueryParams: options?.idpHint ? { kc_idp_hint: options.idpHint } : undefined,
        ui_locales: document.documentElement.lang || "fr",
      });
    } catch (e) {
      setError(authErrorKind(e)); // e.g. Keycloak down: discovery document unreachable
      throw e;
    }
  }, []);

  const logout = useCallback(async () => {
    sessionStorage.removeItem(SIGNED_IN_FLAG);
    const idToken = currentUser?.id_token;
    await userManager.removeUser();
    await userManager.signoutRedirect({ id_token_hint: idToken });
  }, []);

  const value = useMemo(() => ({ status, user, login, logout, error }), [status, user, login, logout, error]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}

import { AlertCircle, RotateCw } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/auth/auth";
import { Button } from "@/components/ui";
import { config } from "@/config";

function GoogleIcon() {
  return (
    <svg viewBox="0 0 48 48" className="size-5" aria-hidden>
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3 0 5.8 1.1 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3 0 5.8 1.1 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  );
}

function YahooIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-5" aria-hidden>
      <path fill="#6001D2" d="M13.1 21.5h-3.4l.1-6.2L4.3 3.5h3.9l3.4 6.3 3.2-6.3h3.9l-5.6 11.7zM18.9 13.1l-2.5-.1 3.7-8.5 2.5.1z" />
    </svg>
  );
}

const ICONS = { google: <GoogleIcon />, yahoo: <YahooIcon /> };

/**
 * Sign-in. The e-mail and password form (Keycloak) always works. The providers switched on in Keycloak
 * (config.ssoProviders: Google, Yahoo) are offered beside it: accounts are created by an administrator or by
 * an invitation, and a provider signs in to the account that has the same e-mail.
 */
export function LoginPage() {
  const { t } = useTranslation();
  const { login, error } = useAuth();
  const [pending, setPending] = useState<"google" | "yahoo" | "email" | null>(null);
  const invited = window.location.pathname.startsWith("/invitations/");

  return (
    <div className="relative flex min-h-dvh items-center justify-center overflow-hidden bg-brand-soft px-4">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0"
        style={{
          background:
            "radial-gradient(60rem 30rem at 110% -10%, rgb(233 162 59 / 0.22), transparent 60%), radial-gradient(50rem 30rem at -10% 110%, rgb(31 111 92 / 0.18), transparent 60%)",
        }}
      />
      <div className="relative w-full max-w-md rounded-2xl border-t-4 border-brand bg-surface p-8 shadow-xl shadow-brand/10">
        <div className="mb-6 flex flex-col items-center gap-3 text-center">
          <img src="/logo.png" alt={t("app.name")} className="h-16 w-auto" />
          <p className="text-muted">{t("app.tagline")}</p>
        </div>
        <h1 className="font-display text-center text-xl font-semibold">
          {invited ? t("auth.invitedTitle") : t("auth.title")}
        </h1>
        <p className="mt-2 text-center text-muted">{invited ? t("auth.invitedSubtitle") : t("auth.subtitle")}</p>
        {error && (
          <div role="alert" className="mt-6 flex gap-3 rounded-lg border border-danger/30 bg-danger-soft p-4 text-left text-danger">
            <AlertCircle className="mt-0.5 size-5 shrink-0" aria-hidden />
            <div>
              <p className="font-semibold">{t(`auth.errors.${error}.title`)}</p>
              <p className="mt-0.5 text-sm">{t(`auth.errors.${error}.body`)}</p>
            </div>
          </div>
        )}
        <div className="mt-8 flex flex-col gap-3">
          {config.ssoProviders.map((provider) => (
            <Button
              key={provider}
              variant="secondary"
              loading={pending === provider}
              onClick={() => {
                setPending(provider);
                void login({ idpHint: provider }).catch(() => setPending(null));
              }}
            >
              {ICONS[provider]}
              {t(`auth.${provider}`)}
            </Button>
          ))}
          {config.ssoProviders.length > 0 && (
            <p className="text-center text-xs uppercase tracking-wide text-muted">{t("auth.or")}</p>
          )}
          <Button
            variant="primary"
            loading={pending === "email"}
            onClick={() => {
              setPending("email");
              void login().catch(() => setPending(null));
            }}
          >
            {error && <RotateCw className="size-4" aria-hidden />}
            {error ? t("auth.retry") : t("auth.email")}
          </Button>
        </div>
      </div>
    </div>
  );
}

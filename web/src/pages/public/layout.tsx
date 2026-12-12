import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { EmptyState } from "@/components/ui";
import { LANGUAGES } from "@/i18n";
import { cn } from "@/lib/utils";

/** Public pages (customers, no sign-in): the shop's content first, Gnango discreet. */
export function PublicLayout({ children }: { children: ReactNode }) {
  const { t, i18n } = useTranslation();
  return (
    <div className="min-h-dvh bg-canvas print:bg-white">
      <main className="mx-auto max-w-4xl px-4 py-6 md:py-10">{children}</main>
      <footer className="mx-auto flex max-w-4xl items-center justify-between px-4 pb-8 text-xs text-muted print:hidden">
        <span>{t("public.poweredBy")}</span>
        <div className="flex gap-1" role="group" aria-label={t("nav.language")}>
          {LANGUAGES.map((lng) => (
            <button
              key={lng}
              type="button"
              aria-pressed={i18n.language === lng}
              onClick={() => void i18n.changeLanguage(lng)}
              className={cn(
                "rounded px-2 py-1 uppercase",
                i18n.language === lng
                  ? "bg-surface text-ink"
                  : "hover:text-ink",
              )}
            >
              {lng}
            </button>
          ))}
        </div>
      </footer>
    </div>
  );
}

export function PublicNotFound() {
  const { t } = useTranslation();
  return <EmptyState>{t("public.notFound")}</EmptyState>;
}

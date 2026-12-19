import { Check, Copy, ExternalLink, Link2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, Card, ErrorBanner, PageHeader } from "@/components/ui";
import { locale } from "@/i18n";
import { useCreatePortfolioLink } from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";

/** Platform admin: creates a link to the private portfolio. Each link works for 24 hours. */
export function AdminPortfolioPage() {
  const { t } = useTranslation();
  const create = useCreatePortfolioLink();
  const [copied, setCopied] = useState(false);
  const link = create.data;

  const copy = async () => {
    if (!link) return;
    await navigator.clipboard.writeText(link.url);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  };

  return (
    <>
      <PageHeader title={t("admin.portfolio.title")} subtitle={t("admin.portfolio.subtitle")} />
      <ErrorBanner error={create.error} onRetry={() => create.mutate()} />
      <Card className="max-w-2xl">
        <Button
          loading={create.isPending}
          onClick={() => {
            setCopied(false);
            create.mutate();
          }}
        >
          <Link2 className="size-4" aria-hidden />
          {create.isPending ? t("admin.portfolio.creating") : t("admin.portfolio.create")}
        </Button>

        {link && (
          <div className="mt-5" aria-live="polite">
            <label htmlFor="portfolio-link" className="text-sm font-medium text-ink">
              {t("admin.portfolio.linkLabel")}
            </label>
            <div className="mt-1 flex gap-2">
              <input
                id="portfolio-link"
                readOnly
                value={link.url}
                onFocus={(e) => e.currentTarget.select()}
                className="h-11 w-full min-w-0 rounded-sm border border-[#8fa397] bg-surface px-3 text-sm text-ink"
              />
              <Button variant="secondary" onClick={() => void copy()} aria-label={t("admin.portfolio.copy")}>
                {copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
                {copied ? t("admin.portfolio.copied") : t("admin.portfolio.copy")}
              </Button>
            </div>
            <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
              <span>{t("admin.portfolio.expires", { date: formatDateTime(link.expires_at, locale()) })}</span>
              <a
                href={link.url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 font-medium text-brand-text hover:underline"
              >
                <ExternalLink className="size-3.5" aria-hidden />
                {t("admin.portfolio.open")}
              </a>
            </p>
          </div>
        )}
        <p className="mt-5 text-xs text-muted">{t("admin.portfolio.hint")}</p>
      </Card>
    </>
  );
}

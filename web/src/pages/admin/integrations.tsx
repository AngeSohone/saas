import type { Integration } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { ChevronRight, CreditCard, Megaphone } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Badge, Card, ErrorBanner, PageHeader, Spinner } from "@/components/ui";
import { locale } from "@/i18n";
import { useIntegrations } from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";

export function statusOf(i: Integration): { tone: "brand" | "warning" | "neutral"; key: "enabled" | "ready" | "todo" } {
  if (i.enabled) return { tone: "brand", key: "enabled" };
  if (i.configured) return { tone: "warning", key: "ready" };
  return { tone: "neutral", key: "todo" };
}

/** Platform integrations: the payment and social-network accounts Gnango itself holds. */
export function IntegrationsPage() {
  const { t } = useTranslation();
  const integrations = useIntegrations();
  if (integrations.isLoading) return <Spinner />;
  const all = integrations.data ?? [];
  const groups = [
    { kind: "payment", icon: CreditCard, items: all.filter((i) => i.kind === "payment") },
    { kind: "social", icon: Megaphone, items: all.filter((i) => i.kind === "social") },
  ] as const;

  return (
    <>
      <PageHeader title={t("admin.integrations.title")} subtitle={t("admin.integrations.subtitle")} />
      <ErrorBanner error={integrations.error} onRetry={() => void integrations.refetch()} />
      {groups.map(({ kind, icon: Icon, items }) => (
        <section key={kind} className="mb-8">
          <h2 className="mb-3 flex items-center gap-2 text-lg font-semibold">
            <Icon className="size-5 text-brand-text" aria-hidden />
            {t(`admin.integrations.kinds.${kind}`)}
          </h2>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {items.map((i) => {
              const status = statusOf(i);
              return (
                <Link key={i.provider} to="/admin/integrations/$provider" params={{ provider: i.provider }} className="group">
                  <Card className="h-full transition-shadow group-hover:shadow-md">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <div className="font-semibold">{t(`admin.providers.${i.provider}.name`)}</div>
                        <p className="mt-1 text-sm text-muted">{t(`admin.providers.${i.provider}.description`)}</p>
                      </div>
                      <ChevronRight className="size-5 shrink-0 text-muted group-hover:text-brand-text" aria-hidden />
                    </div>
                    <div className="mt-4 flex flex-wrap items-center gap-2 text-xs">
                      <Badge tone={status.tone}>{t(`admin.integrations.status.${status.key}`)}</Badge>
                      {i.version > 0 && <Badge>{t(`admin.integrations.environments.${i.environment}`)}</Badge>}
                      {i.updated_at && <span className="text-muted">{formatDateTime(i.updated_at, locale())}</span>}
                    </div>
                  </Card>
                </Link>
              );
            })}
          </div>
        </section>
      ))}
    </>
  );
}

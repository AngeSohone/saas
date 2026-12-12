import { formatMoney } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { Plus } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Badge, Button, Card, CardTitle, EmptyState, ErrorBanner, PageHeader, Spinner } from "@/components/ui";
import { locale } from "@/i18n";
import { useProducts, useProvider, useSaveProvider, useSupplies } from "@/lib/queries";
import { formatDate } from "@/lib/utils";
import { useShop } from "@/shop";

import { ProviderForm } from "./providers";
import { STATUS_TONE } from "./supplies";

export function ProviderDetailPage({ providerId }: { providerId: string }) {
  const { t } = useTranslation();
  const shop = useShop();
  const provider = useProvider(providerId);
  const products = useProducts({ provider_id: providerId, limit: 100 });
  const supplies = useSupplies({ provider_id: providerId, limit: 20 });
  const toggle = useSaveProvider(provider.data);

  if (provider.isLoading) return <Spinner />;
  if (!provider.data) return <ErrorBanner error={provider.error} onRetry={() => void provider.refetch()} />;
  const p = provider.data;
  const canWrite = shop.can("catalog.providers.write");

  return (
    <>
      <PageHeader
        title={p.name}
        subtitle={<Badge tone={p.active ? "brand" : "neutral"}>{p.active ? t("common.active") : t("common.inactive")}</Badge>}
        actions={
          <>
            {canWrite && (
              <Button variant="secondary" loading={toggle.isPending} onClick={() => toggle.mutate({ name: p.name, active: !p.active })}>
                {p.active ? t("common.archive") : t("team.reactivate")}
              </Button>
            )}
            {shop.can("inventory.supply.write") && p.active && (
              <Link to="/supplies/new" search={{ provider: p.id }}>
                <Button>
                  <Plus className="size-4" aria-hidden />
                  {t("supplies.new")}
                </Button>
              </Link>
            )}
          </>
        }
      />
      <ErrorBanner error={toggle.error} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          {canWrite ? (
            <ProviderForm key={p.version} provider={p} onSaved={() => undefined} />
          ) : (
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
              {(
                [
                  ["providers.contact", p.contact_name],
                  ["providers.phone", p.phone],
                  ["providers.email", p.email],
                  ["providers.address", p.address],
                  ["providers.paymentTerms", p.payment_terms],
                  ["providers.leadTime", String(p.lead_time_days)],
                  ["providers.notes", p.notes],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="contents">
                  <dt className="text-muted">{t(label)}</dt>
                  <dd>{value || "—"}</dd>
                </div>
              ))}
            </dl>
          )}
        </Card>
        <div className="flex flex-col gap-6">
          <Card>
            <CardTitle>{t("providers.products")}</CardTitle>
            {products.isLoading ? (
              <Spinner />
            ) : !products.data?.items.length ? (
              <EmptyState>{t("providers.productsEmpty")}</EmptyState>
            ) : (
              <ul className="divide-y divide-line">
                {products.data.items.map((pr) => (
                  <li key={pr.id} className="flex items-center justify-between py-2">
                    <Link to="/products/$productId" params={{ productId: pr.id }} className="text-brand-dark hover:underline">
                      {pr.name}
                    </Link>
                    <span className="text-sm text-muted">{pr.variants.length} {t("products.variants").toLowerCase()}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card>
            <CardTitle>{t("providers.supplies")}</CardTitle>
            {supplies.isLoading ? (
              <Spinner />
            ) : !supplies.data?.items.length ? (
              <EmptyState>{t("supplies.empty")}</EmptyState>
            ) : (
              <ul className="divide-y divide-line">
                {supplies.data.items.map((s) => (
                  <li key={s.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                    <Link to="/supplies/$supplyId" params={{ supplyId: s.id }} className="text-brand-dark hover:underline">
                      {s.reference ?? (s.received_at ? formatDate(s.received_at, locale()) : t(`supplies.status.${s.status}`))}
                    </Link>
                    <Badge tone={STATUS_TONE[s.status]}>{t(`supplies.status.${s.status}`)}</Badge>
                    <span className="ml-auto tabular-nums">{formatMoney(s.total, locale())}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}

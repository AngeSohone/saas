import { ProductReviewsAdmin } from "@/components/product-reviews-admin";
import { formatMoney } from "@gnango/api-client";
import { Link, Navigate } from "@tanstack/react-router";
import { AlertTriangle, BarChart3, Package, Plus, Truck } from "lucide-react";
import { useTranslation } from "react-i18next";

import {
  Badge,
  Button,
  Card,
  CardTitle,
  EmptyState,
  PageHeader,
  Spinner,
} from "@/components/ui";
import { locale } from "@/i18n";
import { useProviderNames, useStock, useSupplies } from "@/lib/queries";
import { formatDate } from "@/lib/utils";
import { useShop } from "@/shop";

import { GettingStartedCard } from "./getting-started";
import { STATUS_TONE } from "./supplies";

export function DashboardPage() {
  // a platform admin without a shop of their own lands on the platform pages (no shop queries)
  return useShop().current ? <ShopDashboard /> : <Navigate to="/admin/shops" />;
}

function ShopDashboard() {
  const { t } = useTranslation();
  const shop = useShop();
  const canStock = shop.can("inventory.stock.read");
  const low = useStock({ low_only: true });
  const supplies = useSupplies({ limit: 5 });
  const providerNames = useProviderNames();
  const name = shop.me?.name?.split(" ")[0] ?? shop.me?.email ?? "";

  return (
    <>
      <PageHeader
        title={t("dashboard.hello", { name })}
        subtitle={shop.current?.name}
      />
      <GettingStartedCard />
      <div className="mb-6 flex flex-wrap gap-3">
        {shop.can("sales.read") && (
          <Link to="/analytics">
            <Button variant="secondary">
              <BarChart3 className="size-4" aria-hidden />
              {t("analytics.open")}
            </Button>
          </Link>
        )}
        {shop.can("catalog.write") && (
          <Link to="/products/new">
            <Button variant="secondary">
              <Package className="size-4" aria-hidden />
              {t("dashboard.newProduct")}
            </Button>
          </Link>
        )}
        {shop.can("inventory.supply.write") && (
          <Link to="/supplies/new">
            <Button>
              <Truck className="size-4" aria-hidden />
              {t("dashboard.newSupply")}
            </Button>
          </Link>
        )}
      </div>
      {canStock && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardTitle
              action={
                <AlertTriangle className="size-5 text-accent" aria-hidden />
              }
            >
              {t("dashboard.lowStock")}
            </CardTitle>
            {low.isLoading ? (
              <Spinner />
            ) : !low.data?.items.length ? (
              <EmptyState>{t("dashboard.lowStockEmpty")}</EmptyState>
            ) : (
              <ul className="divide-y divide-line">
                {low.data.items.slice(0, 10).map((s) => (
                  <li
                    key={s.id}
                    className="flex items-center justify-between py-2 text-sm"
                  >
                    <Link
                      to="/stock"
                      className="text-brand-dark hover:underline"
                    >
                      {s.label}
                    </Link>
                    <span className="tabular-nums">
                      <span className="font-semibold text-danger">
                        {s.available}
                      </span>
                      <span className="text-muted"> / {s.min_level}</span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card>
            <CardTitle
              action={
                shop.can("inventory.supply.write") && (
                  <Link
                    to="/supplies/new"
                    aria-label={t("dashboard.newSupply")}
                  >
                    <Plus className="size-5 text-brand-text" aria-hidden />
                  </Link>
                )
              }
            >
              {t("dashboard.recentSupplies")}
            </CardTitle>
            {supplies.isLoading ? (
              <Spinner />
            ) : !supplies.data?.items.length ? (
              <EmptyState>{t("dashboard.recentSuppliesEmpty")}</EmptyState>
            ) : (
              <ul className="divide-y divide-line">
                {supplies.data.items.map((s) => (
                  <li
                    key={s.id}
                    className="flex items-center gap-3 py-2 text-sm"
                  >
                    <Link
                      to="/supplies/$supplyId"
                      params={{ supplyId: s.id }}
                      className="text-brand-dark hover:underline"
                    >
                      {s.provider_id
                        ? (providerNames.get(s.provider_id) ?? "…")
                        : t("supplies.noProvider")}
                    </Link>
                    <Badge tone={STATUS_TONE[s.status]}>
                      {t(`supplies.status.${s.status}`)}
                    </Badge>
                    <span className="ml-auto text-muted">
                      {formatDate(s.received_at, locale())}
                    </span>
                    <span className="tabular-nums">
                      {formatMoney(s.total, locale())}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
      <div className="mt-6">
        <ProductReviewsAdmin />
      </div>
    </>
  );
}

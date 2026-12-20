import { formatMoney } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { ImageOff, TrendingDown, TrendingUp, Truck } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  Badge,
  Button,
  Card,
  CardTitle,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Spinner,
} from "@/components/ui";
import { AnalyticsGate, AnalyticsTabs } from "@/components/analytics-gate";
import { locale } from "@/i18n";
import { useStock } from "@/lib/queries";
import { useAnalytics } from "@/lib/sales-queries";
import { useShop } from "@/shop";

const day = (offset: number) => {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return d.toISOString().slice(0, 10);
};

const PERIODS = [
  { id: "7", days: 7 },
  { id: "30", days: 30 },
  { id: "90", days: 90 },
] as const;

type Figure = {
  product_id: string | null;
  name: string;
  image: string | null;
  units: number;
  revenue: { amount: number; currency: "XOF" | "EUR" | "USD" };
};

/** Dashboard > Analyse: revenue, the 10 best and 10 worst sellers, and what needs restocking. */
export function AnalyticsPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const [period, setPeriod] = useState<string>("30");
  const [start, setStart] = useState(day(-29));
  const [end, setEnd] = useState(day(0));
  const pick = (id: string, days: number) => {
    setPeriod(id);
    setStart(day(-(days - 1)));
    setEnd(day(0));
  };
  const report = useAnalytics({ start, end }, shop.has("analytics"));
  const low = useStock({ low_only: true });
  const money = (m: { amount: number; currency: "XOF" | "EUR" | "USD" }) =>
    formatMoney(m, locale());
  const a = report.data;
  const trend =
    a && a.previous_revenue.amount > 0
      ? Math.round(
          ((a.revenue.amount - a.previous_revenue.amount) /
            a.previous_revenue.amount) *
            100,
        )
      : null;
  const peak = Math.max(1, ...(a?.days ?? []).map((d) => d.revenue.amount));

  return (
    <>
      <PageHeader
        title={t("analytics.title")}
        subtitle={t("analytics.subtitle")}
      />
      <AnalyticsTabs active="overview" />
      <AnalyticsGate>
      <Card className="mb-6 flex flex-wrap items-end gap-3">
        <div className="flex gap-2" role="group" aria-label={t("analytics.period")}>
          {PERIODS.map((p) => (
            <Button
              key={p.id}
              variant={period === p.id ? "primary" : "secondary"}
              onClick={() => pick(p.id, p.days)}
            >
              {t("analytics.lastDays", { days: p.days })}
            </Button>
          ))}
        </div>
        <Field label={t("analytics.from")}>
          {(p) => (
            <Input
              {...p}
              type="date"
              value={start}
              onChange={(e) => {
                setPeriod("custom");
                setStart(e.target.value);
              }}
            />
          )}
        </Field>
        <Field label={t("analytics.to")}>
          {(p) => (
            <Input
              {...p}
              type="date"
              value={end}
              onChange={(e) => {
                setPeriod("custom");
                setEnd(e.target.value);
              }}
            />
          )}
        </Field>
      </Card>
      <ErrorBanner error={report.error} onRetry={() => void report.refetch()} />
      {report.isLoading || !a ? (
        <Spinner />
      ) : (
        <>
          <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Card className="py-3">
              <p className="text-sm text-muted">{t("analytics.revenue")}</p>
              <p className="text-2xl font-semibold tabular-nums">
                {money(a.revenue)}
              </p>
              {trend !== null && (
                <p
                  className={`mt-1 flex items-center gap-1 text-xs ${trend >= 0 ? "text-brand-text" : "text-danger"}`}
                >
                  {trend >= 0 ? (
                    <TrendingUp className="size-3" aria-hidden />
                  ) : (
                    <TrendingDown className="size-3" aria-hidden />
                  )}
                  {t("analytics.trend", {
                    value: `${trend >= 0 ? "+" : ""}${trend}`,
                  })}
                </p>
              )}
            </Card>
            <Card className="py-3">
              <p className="text-sm text-muted">{t("analytics.orders")}</p>
              <p className="text-2xl font-semibold tabular-nums">{a.orders}</p>
            </Card>
            <Card className="py-3">
              <p className="text-sm text-muted">{t("analytics.basket")}</p>
              <p className="text-2xl font-semibold tabular-nums">
                {money(a.average_basket)}
              </p>
            </Card>
            <Card className="py-3">
              <p className="text-sm text-muted">{t("analytics.vat")}</p>
              <p className="text-2xl font-semibold tabular-nums">
                {money(a.vat)}
              </p>
            </Card>
          </div>

          <Card className="mb-6">
            <CardTitle>{t("analytics.daily")}</CardTitle>
            {a.days.length === 0 ? (
              <EmptyState>{t("analytics.noSales")}</EmptyState>
            ) : (
              <div
                className="flex h-40 items-end gap-1"
                role="img"
                aria-label={t("analytics.daily")}
              >
                {a.days.map((d) => (
                  <div
                    key={d.day}
                    title={`${d.day} · ${money(d.revenue)} · ${d.orders}`}
                    className="min-w-1 flex-1 rounded-t bg-brand"
                    style={{
                      height: `${Math.max(4, (d.revenue.amount / peak) * 100)}%`,
                    }}
                  />
                ))}
              </div>
            )}
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <FigureList
              title={t("analytics.top")}
              empty={t("analytics.noSales")}
              items={a.top}
              money={money}
              tone="best"
            />
            <FigureList
              title={t("analytics.flop")}
              empty={t("analytics.noProducts")}
              items={a.flop}
              money={money}
              tone="worst"
            />
          </div>

          <Card className="mt-6">
            <CardTitle
              action={
                shop.can("inventory.supply.write") && (
                  <Link to="/supplies/new">
                    <Button size="sm">
                      <Truck className="size-4" aria-hidden />
                      {t("dashboard.newSupply")}
                    </Button>
                  </Link>
                )
              }
            >
              {t("analytics.restock")}
            </CardTitle>
            {low.isLoading ? (
              <Spinner />
            ) : !low.data?.items.length ? (
              <EmptyState>{t("dashboard.lowStockEmpty")}</EmptyState>
            ) : (
              <ul className="divide-y divide-line">
                {[...low.data.items]
                  .sort(
                    (x, y) =>
                      x.available - x.min_level - (y.available - y.min_level),
                  )
                  .map((s) => (
                    <li
                      key={s.id}
                      className="flex items-center justify-between gap-3 py-2 text-sm"
                    >
                      <Link to="/stock" className="text-brand-dark hover:underline">
                        {s.label}
                      </Link>
                      <span className="flex items-center gap-3 tabular-nums">
                        <span>
                          <span className="font-semibold text-danger">
                            {s.available}
                          </span>
                          <span className="text-muted"> / {s.min_level}</span>
                        </span>
                        <Badge tone="warning">
                          {t("analytics.missing", {
                            count: Math.max(1, s.min_level - s.available),
                          })}
                        </Badge>
                      </span>
                    </li>
                  ))}
              </ul>
            )}
          </Card>
        </>
      )}
      </AnalyticsGate>
    </>
  );
}

function FigureList({
  title,
  empty,
  items,
  money,
  tone,
}: {
  title: string;
  empty: string;
  items: Figure[];
  money: (m: Figure["revenue"]) => string;
  tone: "best" | "worst";
}) {
  const { t } = useTranslation();
  return (
    <Card>
      <CardTitle>{title}</CardTitle>
      {items.length === 0 ? (
        <EmptyState>{empty}</EmptyState>
      ) : (
        <ol className="divide-y divide-line">
          {items.map((f, i) => (
            <li
              key={`${f.product_id ?? f.name}-${i}`}
              className="flex items-center gap-3 py-2 text-sm"
            >
              <span className="w-5 text-right text-muted tabular-nums">
                {i + 1}
              </span>
              {f.image ? (
                <img
                  src={f.image}
                  alt=""
                  className="size-9 shrink-0 rounded-md border border-line object-cover"
                />
              ) : (
                <span className="grid size-9 shrink-0 place-items-center rounded-md border border-line text-muted">
                  <ImageOff className="size-4" aria-hidden />
                </span>
              )}
              <span className="min-w-0 flex-1 truncate font-medium">
                {f.product_id ? (
                  <Link
                    to="/products/$productId"
                    params={{ productId: f.product_id }}
                    className="hover:underline"
                  >
                    {f.name}
                  </Link>
                ) : (
                  f.name
                )}
              </span>
              <span className="text-right tabular-nums">
                <span
                  className={
                    tone === "worst" && f.units === 0
                      ? "font-semibold text-danger"
                      : "font-semibold"
                  }
                >
                  {t("analytics.units", { count: f.units })}
                </span>
                <span className="block text-xs text-muted">
                  {money(f.revenue)}
                </span>
              </span>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

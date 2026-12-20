import { formatMoney, parseAmount } from "@gnango/api-client";
import { Trash2 } from "lucide-react";
import { type FormEvent, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { AnalyticsGate, AnalyticsTabs } from "@/components/analytics-gate";
import { useToast } from "@/components/toast";
import {
  Button,
  Card,
  CardTitle,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { locale } from "@/i18n";
import { useSupplySpending } from "@/lib/queries";
import {
  useCustomerZones,
  useDeleteExpense,
  useExpenses,
  useMonthlyReport,
  useRecordExpense,
} from "@/lib/sales-queries";
import { countryName } from "@/pages/admin/shops";
import { useShop } from "@/shop";

type Cur = "XOF" | "EUR" | "USD";
const CATEGORIES = ["rent", "salaries", "transport", "marketing", "utilities", "taxes", "other"] as const;
const today = () => new Date().toISOString().slice(0, 10);

function monthName(key: string) {
  const [y, m] = key.split("-").map(Number);
  return new Intl.DateTimeFormat(locale(), { month: "short", year: "numeric" }).format(new Date(y ?? 2000, (m ?? 1) - 1, 1));
}

/** Dashboard > Analyse > Mensuelle (Business plan, owner): sales, supplies, charges, cash flow and result. */
export function MonthlyAnalyticsPage() {
  const { t } = useTranslation();
  return (
    <>
      <PageHeader title={t("analytics.title")} subtitle={t("analytics.monthly.subtitle")} />
      <AnalyticsTabs active="monthly" />
      <AnalyticsGate>
        <MonthlyBody />
      </AnalyticsGate>
    </>
  );
}

function MonthlyBody() {
  const { t } = useTranslation();
  const [months, setMonths] = useState(12);
  const report = useMonthlyReport(months);
  const supplies = useSupplySpending(months);
  const currency = (useShop().current?.currency ?? "XOF") as Cur;
  const money = (amount: number) => formatMoney({ amount, currency }, locale());

  const rows = useMemo(() => {
    const spent = new Map((supplies.data ?? []).map((s) => [s.month, s.total.amount]));
    return (report.data?.months ?? []).map((m) => {
      const supply = spent.get(m.month) ?? 0;
      return {
        ...m,
        supply,
        cash: m.revenue.amount - supply - m.charges.amount,
        result: m.net_revenue.amount - supply - m.charges.amount,
      };
    });
  }, [report.data, supplies.data]);
  const sum = (pick: (r: (typeof rows)[number]) => number) => rows.reduce((a, r) => a + pick(r), 0);
  const peak = Math.max(1, ...rows.map((r) => Math.abs(r.result)));

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-end gap-3">
        <Field label={t("analytics.monthly.window")}>
          {(p) => (
            <Select {...p} value={months} onChange={(e) => setMonths(Number(e.target.value))}>
              {[6, 12, 24].map((n) => (
                <option key={n} value={n}>
                  {t("analytics.monthly.lastMonths", { count: n })}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
      <ErrorBanner error={report.error ?? supplies.error} onRetry={() => void report.refetch()} />
      {report.isLoading ? (
        <Spinner />
      ) : (
        <>
          <Card>
            <CardTitle>{t("analytics.monthly.summary")}</CardTitle>
            <p className="mb-3 text-xs text-muted">{t("analytics.monthly.formulas")}</p>
            <Table>
              <thead>
                <tr>
                  <Th>{t("analytics.monthly.month")}</Th>
                  <Th className="text-right">{t("analytics.monthly.sales")}</Th>
                  <Th className="text-right">{t("analytics.monthly.salesNet")}</Th>
                  <Th className="text-right">{t("analytics.monthly.supplies")}</Th>
                  <Th className="text-right">{t("analytics.monthly.charges")}</Th>
                  <Th className="text-right">{t("analytics.monthly.cash")}</Th>
                  <Th className="text-right">{t("analytics.monthly.result")}</Th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.month}>
                    <Td className="capitalize">{monthName(r.month)}</Td>
                    <Td className="text-right tabular-nums">{money(r.revenue.amount)}</Td>
                    <Td className="text-right tabular-nums">{money(r.net_revenue.amount)}</Td>
                    <Td className="text-right tabular-nums">{money(r.supply)}</Td>
                    <Td className="text-right tabular-nums">{money(r.charges.amount)}</Td>
                    <Td className={`text-right tabular-nums ${r.cash < 0 ? "text-danger" : ""}`}>{money(r.cash)}</Td>
                    <Td className={`text-right font-semibold tabular-nums ${r.result < 0 ? "text-danger" : ""}`}>
                      {money(r.result)}
                    </Td>
                  </tr>
                ))}
                <tr className="font-semibold">
                  <Td>{t("analytics.monthly.total")}</Td>
                  <Td className="text-right tabular-nums">{money(sum((r) => r.revenue.amount))}</Td>
                  <Td className="text-right tabular-nums">{money(sum((r) => r.net_revenue.amount))}</Td>
                  <Td className="text-right tabular-nums">{money(sum((r) => r.supply))}</Td>
                  <Td className="text-right tabular-nums">{money(sum((r) => r.charges.amount))}</Td>
                  <Td className="text-right tabular-nums">{money(sum((r) => r.cash))}</Td>
                  <Td className="text-right tabular-nums">{money(sum((r) => r.result))}</Td>
                </tr>
              </tbody>
            </Table>
          </Card>

          <Card>
            <CardTitle>{t("analytics.monthly.resultChart")}</CardTitle>
            <div className="flex h-40 items-center gap-1" role="img" aria-label={t("analytics.monthly.resultChart")}>
              {rows.map((r) => (
                <div key={r.month} className="relative flex h-full flex-1 flex-col justify-center" title={`${monthName(r.month)} · ${money(r.result)}`}>
                  <div className="flex h-1/2 items-end">
                    {r.result > 0 && <div className="w-full rounded-t bg-brand" style={{ height: `${Math.max(4, (r.result / peak) * 100)}%` }} />}
                  </div>
                  <div className="flex h-1/2 items-start border-t border-line">
                    {r.result < 0 && <div className="w-full rounded-b bg-danger" style={{ height: `${Math.max(4, (-r.result / peak) * 100)}%` }} />}
                  </div>
                </div>
              ))}
            </div>
          </Card>

          <Card>
            <CardTitle>{t("analytics.monthly.carts")}</CardTitle>
            <p className="mb-3 text-xs text-muted">{t("analytics.monthly.cartsHint")}</p>
            <Table>
              <thead>
                <tr>
                  <Th>{t("analytics.monthly.month")}</Th>
                  <Th className="text-right">{t("analytics.monthly.cartsStarted")}</Th>
                  <Th className="text-right">{t("analytics.monthly.cartsPaid")}</Th>
                  <Th className="text-right">{t("analytics.monthly.cartsAbandoned")}</Th>
                  <Th className="text-right">{t("analytics.monthly.conversion")}</Th>
                  <Th className="text-right">{t("analytics.monthly.averageCart")}</Th>
                  <Th className="text-right">{t("analytics.monthly.abandonedValue")}</Th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.month}>
                    <Td className="capitalize">{monthName(r.month)}</Td>
                    <Td className="text-right tabular-nums">{r.carts}</Td>
                    <Td className="text-right tabular-nums">{r.carts_paid}</Td>
                    <Td className="text-right tabular-nums">{r.carts_abandoned}</Td>
                    <Td className="text-right tabular-nums">{r.carts ? `${Math.round(r.conversion * 100)} %` : "—"}</Td>
                    <Td className="text-right tabular-nums">{r.carts ? money(r.average_cart.amount) : "—"}</Td>
                    <Td className="text-right tabular-nums">{money(r.abandoned_value.amount)}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </Card>
        </>
      )}
      <Zones months={months} money={money} />
      <Charges currency={currency} money={money} months={months} />
    </div>
  );
}

function Zones({ months, money }: { months: number; money: (n: number) => string }) {
  const { t } = useTranslation();
  const start = useMemo(() => {
    const d = new Date();
    d.setMonth(d.getMonth() - (months - 1), 1);
    return d.toISOString().slice(0, 10);
  }, [months]);
  const zones = useCustomerZones({ start, end: today() });
  const z = zones.data;
  const total = Math.max(1, ...(z?.countries ?? []).map((c) => c.spent.amount));
  const place = (country: string, city: string) =>
    [city, country ? countryName(country, locale()) : ""].filter(Boolean).join(", ") || t("analytics.monthly.unknownZone");
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardTitle>{t("analytics.monthly.zones")}</CardTitle>
        <ErrorBanner error={zones.error} onRetry={() => void zones.refetch()} />
        {zones.isLoading ? (
          <Spinner />
        ) : !z?.countries.length ? (
          <EmptyState>{t("analytics.noSales")}</EmptyState>
        ) : (
          <ul className="flex flex-col gap-3 text-sm">
            {z.countries.map((c) => (
              <li key={c.country || "?"}>
                <div className="flex justify-between gap-3">
                  <span className="font-medium">{place(c.country, "")}</span>
                  <span className="tabular-nums">
                    {money(c.spent.amount)} · {t("analytics.monthly.customers", { count: c.customers })}
                  </span>
                </div>
                <div className="mt-1 h-2 rounded bg-canvas">
                  <div className="h-2 rounded bg-brand" style={{ width: `${(c.spent.amount / total) * 100}%` }} />
                </div>
                <ul className="mt-1 text-xs text-muted">
                  {z.cities
                    .filter((x) => x.country === c.country && x.city)
                    .map((x) => (
                      <li key={x.city} className="flex justify-between">
                        <span>{x.city}</span>
                        <span className="tabular-nums">
                          {money(x.spent.amount)} · {t("analytics.monthly.customers", { count: x.customers })}
                        </span>
                      </li>
                    ))}
                </ul>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card>
        <CardTitle>{t("analytics.monthly.bestCustomers")}</CardTitle>
        {!z?.top_customers.length ? (
          <EmptyState>{t("analytics.noSales")}</EmptyState>
        ) : (
          <ol className="divide-y divide-line text-sm">
            {z.top_customers.map((c, i) => (
              <li key={c.customer_id} className="flex items-center gap-3 py-2">
                <span className="w-5 text-right text-muted tabular-nums">{i + 1}</span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{c.name || "—"}</span>
                  <span className="block text-xs text-muted">{place(c.country, c.city)}</span>
                </span>
                <span className="text-right tabular-nums">
                  <span className="font-semibold">{money(c.spent.amount)}</span>
                  <span className="block text-xs text-muted">{t("analytics.monthly.ordersCount", { count: c.orders })}</span>
                </span>
              </li>
            ))}
          </ol>
        )}
      </Card>
    </div>
  );
}

function Charges({ currency, money, months }: { currency: Cur; money: (n: number) => string; months: number }) {
  const { t } = useTranslation();
  const toast = useToast();
  const start = useMemo(() => {
    const d = new Date();
    d.setMonth(d.getMonth() - (months - 1), 1);
    return d.toISOString().slice(0, 10);
  }, [months]);
  const list = useExpenses({ start });
  const record = useRecordExpense();
  const remove = useDeleteExpense();
  const [category, setCategory] = useState<(typeof CATEGORIES)[number]>("rent");
  const [label, setLabel] = useState("");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(today());
  const [error, setError] = useState<string>();

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const minor = parseAmount(amount, currency);
    if (!minor) return setError(t("analytics.monthly.amountInvalid"));
    setError(undefined);
    record.mutate(
      { spent_on: date, category, label: label.trim(), amount_minor: minor },
      {
        onSuccess: () => {
          setLabel("");
          setAmount("");
          toast(t("analytics.monthly.chargeSaved"));
        },
      },
    );
  };

  return (
    <Card>
      <CardTitle>{t("analytics.monthly.chargesTitle")}</CardTitle>
      <p className="mb-3 text-xs text-muted">{t("analytics.monthly.chargesHint")}</p>
      <form onSubmit={submit} className="mb-4 grid items-end gap-3 md:grid-cols-[9rem_10rem_1fr_9rem_auto]">
        <Field label={t("analytics.monthly.date")}>
          {(p) => <Input {...p} type="date" value={date} onChange={(e) => setDate(e.target.value)} required />}
        </Field>
        <Field label={t("analytics.monthly.category")}>
          {(p) => (
            <Select {...p} value={category} onChange={(e) => setCategory(e.target.value as typeof category)}>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {t(`analytics.monthly.categories.${c}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("analytics.monthly.label")} optional>
          {(p) => <Input {...p} maxLength={120} value={label} onChange={(e) => setLabel(e.target.value)} />}
        </Field>
        <Field label={`${t("analytics.monthly.amount")} (${currency})`} error={error}>
          {(p) => <Input {...p} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />}
        </Field>
        <Button type="submit" disabled={record.isPending}>
          {t("common.add")}
        </Button>
      </form>
      <ErrorBanner error={record.error ?? list.error ?? remove.error} />
      {list.isLoading ? (
        <Spinner />
      ) : !list.data?.length ? (
        <EmptyState>{t("analytics.monthly.noCharges")}</EmptyState>
      ) : (
        <ul className="divide-y divide-line text-sm">
          {list.data.map((c) => (
            <li key={c.id} className="flex items-center gap-3 py-2">
              <span className="w-24 shrink-0 text-muted tabular-nums">{c.spent_on}</span>
              <span className="min-w-0 flex-1 truncate">
                <span className="font-medium">{c.label}</span>{" "}
                <span className="text-xs text-muted">{t(`analytics.monthly.categories.${c.category}`)}</span>
              </span>
              <span className="tabular-nums">{money(c.amount.amount)}</span>
              <Button
                variant="ghost"
                size="sm"
                aria-label={t("common.delete")}
                title={t("common.delete")}
                onClick={() => remove.mutate(c.id)}
              >
                <Trash2 className="size-4" aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

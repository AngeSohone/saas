import type { Plan } from "@gnango/api-client";
import { formatMoney } from "@gnango/api-client";
import { Link, useNavigate } from "@tanstack/react-router";
import { Check, CreditCard, FlaskConical, Lock, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Pagination, usePaged } from "@/components/pagination";
import { Badge, Button, Card, CardTitle, ErrorBanner, PageHeader, Select, Spinner, Table, Td, Th } from "@/components/ui";
import { locale } from "@/i18n";
import { useBilling, useSandboxOutcome, useStartPayment } from "@/lib/queries";
import { cn, formatDate } from "@/lib/utils";
import { useShop } from "@/shop";

const PAID_PLANS: Plan[] = ["standard", "business"];
const DURATIONS = [1, 3, 6, 12];
export const PAYMENT_TONE = { pending: "warning", paid: "brand", failed: "danger" } as const;

/** Owner: renew or change the plan, pay online, see past payments. */
export function BillingPage() {
  const { t } = useTranslation();
  const billing = useBilling();
  const start = useStartPayment();
  const [plan, setPlan] = useState<Plan>("standard");
  const [months, setMonths] = useState(12);
  const paged = usePaged(billing.data?.payments);
  if (billing.isLoading) return <Spinner />;
  if (!billing.data) return <ErrorBanner error={billing.error} onRetry={() => void billing.refetch()} />;
  const b = billing.data;
  const monthly = b.prices.find((p) => p.plan === plan)?.monthly;
  const total = monthly ? { amount: monthly.amount * months, currency: monthly.currency } : null;
  const current = b.subscription;

  return (
    <>
      <PageHeader title={t("billing.title")} subtitle={t("billing.subtitle")} />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardTitle>{t("billing.choosePlan")}</CardTitle>
          <div role="radiogroup" aria-label={t("billing.choosePlan")} className="grid gap-3 sm:grid-cols-2">
            {PAID_PLANS.map((p) => {
              const price = b.prices.find((x) => x.plan === p)?.monthly;
              const selected = p === plan;
              return (
                <button
                  key={p}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  onClick={() => setPlan(p)}
                  className={cn(
                    "relative rounded-lg border p-4 text-left transition-colors",
                    selected ? "border-brand bg-brand-soft ring-2 ring-brand/30" : "border-line hover:border-brand/50",
                  )}
                >
                  {selected && <Check className="absolute right-3 top-3 size-4 text-brand-text" aria-hidden />}
                  <div className="font-display text-lg font-semibold">{t(`admin.plans.${p}`)}</div>
                  <div className="mt-1 text-2xl font-semibold tabular-nums">
                    {formatMoney(price ?? null, locale())}
                    <span className="text-sm font-normal text-muted"> {t("billing.perMonth")}</span>
                  </div>
                  <p className="mt-2 text-sm text-muted">{t(`billing.planPitch.${p}`)}</p>
                  {current.plan === p && <Badge tone="brand">{t("billing.currentPlan")}</Badge>}
                </button>
              );
            })}
          </div>
          <div className="mt-5 flex flex-wrap items-end gap-4">
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              {t("billing.duration")}
              <Select className="w-44" value={months} onChange={(e) => setMonths(Number(e.target.value))}>
                {DURATIONS.map((m) => (
                  <option key={m} value={m}>
                    {t("billing.months", { count: m })}
                  </option>
                ))}
              </Select>
            </label>
            <div className="ml-auto text-right">
              <div className="text-sm text-muted">{t("billing.total")}</div>
              <div className="text-2xl font-semibold tabular-nums">{formatMoney(total, locale())}</div>
            </div>
          </div>
          <div className="mt-5">
            <ErrorBanner error={start.error} />
            {b.online ? (
              <Button
                className="w-full"
                loading={start.isPending}
                disabled={!total}
                onClick={() =>
                  void start
                    .mutateAsync({ plan, months })
                    .then((payment) => payment.checkout_url && window.location.assign(payment.checkout_url))
                    .catch(() => {})
                }
              >
                <CreditCard className="size-4" aria-hidden />
                {t("billing.pay", { amount: formatMoney(total, locale()) })}
              </Button>
            ) : (
              <p className="rounded-md bg-warning-soft px-4 py-3 text-sm text-warning">{t("billing.unavailable")}</p>
            )}
            <p className="mt-2 text-center text-xs text-muted">
              <Lock className="mr-1 inline size-3" aria-hidden />
              {t("billing.payWith", { method: t(`admin.billing.methods.${b.method}`) })}
            </p>
          </div>
        </Card>
        <Card>
          <CardTitle>{t("settings.plan")}</CardTitle>
          <div className="font-display text-2xl font-semibold">{t(`admin.plans.${current.plan}`)}</div>
          <Badge tone={current.blocked ? "danger" : "brand"}>{t(`admin.subscription.status.${current.status}`)}</Badge>
          {current.ends_at && (
            <p className="mt-2 text-sm text-muted">{t("settings.planEnds", { date: formatDate(current.ends_at, locale()) })}</p>
          )}
          <p className="mt-4 text-sm text-muted">{t("billing.extendHint")}</p>
        </Card>
      </div>

      <h2 className="mb-3 mt-8 text-lg font-semibold">{t("billing.history")}</h2>
      {!b.payments.length ? (
        <p className="text-muted">{t("admin.billing.empty")}</p>
      ) : (
        <>
          <PaymentsTable payments={paged.items} />
          <Pagination {...paged.pagination} />
        </>
      )}
    </>
  );
}

export function PaymentsTable({ payments }: { payments: NonNullable<ReturnType<typeof useBilling>["data"]>["payments"] }) {
  const { t } = useTranslation();
  return (
    <Table>
      <thead>
        <tr>
          <Th>{t("common.date")}</Th>
          <Th>{t("admin.billing.plan")}</Th>
          <Th className="hidden sm:table-cell">{t("admin.billing.method")}</Th>
          <Th>{t("common.status")}</Th>
          <Th className="text-right">{t("admin.billing.amount")}</Th>
        </tr>
      </thead>
      <tbody>
        {payments.map((p) => (
          <tr key={p.id}>
            <Td className="whitespace-nowrap">{formatDate(p.paid_at ?? p.created_at, locale())}</Td>
            <Td>
              {t(`admin.plans.${p.plan}`)} · {t("billing.months", { count: p.months })}
              {p.reference && <span className="block text-xs text-muted">{p.reference}</span>}
            </Td>
            <Td className="hidden sm:table-cell">{t(`admin.billing.methods.${p.method}`)}</Td>
            <Td>
              <Badge tone={PAYMENT_TONE[p.status]}>{t(`admin.billing.statuses.${p.status}`)}</Badge>
            </Td>
            <Td className="text-right tabular-nums">{formatMoney(p.amount, locale())}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

/** Dev only: stands in for the SPI / Stripe checkout page. No real money moves. */
export function SandboxCheckoutPage({ paymentId }: { paymentId: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const outcome = useSandboxOutcome(paymentId);
  const result = outcome.data?.status;
  return (
    <Card className="mx-auto mt-6 max-w-md p-8 text-center">
      <div className="mx-auto mb-4 flex size-12 items-center justify-center rounded-2xl bg-warning-soft text-warning">
        <FlaskConical className="size-6" aria-hidden />
      </div>
      <h1 className="font-display text-xl font-semibold">{t("sandbox.title")}</h1>
      <p className="mt-2 text-sm text-muted">{t("sandbox.body")}</p>
      <ErrorBanner error={outcome.error} />
      {result ? (
        <>
          <p className={cn("mt-6 font-semibold", result === "paid" ? "text-brand-text" : "text-danger")}>
            {t(result === "paid" ? "sandbox.done" : "sandbox.failed")}
          </p>
          <Button className="mt-4" onClick={() => void navigate({ to: "/billing" })}>
            {t("sandbox.back")}
          </Button>
        </>
      ) : (
        <div className="mt-6 flex flex-col gap-2">
          <Button loading={outcome.isPending} onClick={() => outcome.mutate(true)}>
            {t("sandbox.pay")}
          </Button>
          <Button variant="secondary" disabled={outcome.isPending} onClick={() => outcome.mutate(false)}>
            {t("sandbox.fail")}
          </Button>
        </div>
      )}
    </Card>
  );
}

/** Every shop page while the plan is expired or the shop suspended: why, and how to reopen it. */
export function BlockedPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const owner = shop.can("account.billing.manage");
  const billing = useBilling(owner);
  const sub = billing.data?.subscription;
  const suspended = shop.plan?.status === "suspended";
  const nonPayment = sub?.suspension?.reason === "non_payment";
  return (
    <Card className="mx-auto mt-6 max-w-xl p-8 text-center">
      <div className="mx-auto mb-4 flex size-12 items-center justify-center rounded-2xl bg-danger-soft text-danger">
        <ShieldAlert className="size-6" aria-hidden />
      </div>
      <h1 className="font-display text-2xl font-semibold">
        {t(suspended ? "blocked.suspendedTitle" : "blocked.expiredTitle")}
      </h1>
      <p className="mt-3 text-muted">
        {t(suspended ? (nonPayment ? "blocked.nonPaymentBody" : "blocked.suspendedBody") : "blocked.expiredBody", {
          shop: shop.current?.name,
        })}
      </p>
      {sub?.suspension?.note && (
        <p className="mt-4 rounded-md bg-canvas px-4 py-3 text-sm">{t("blocked.note", { note: sub.suspension.note })}</p>
      )}
      {owner ? (
        (!suspended || nonPayment) && (
          <Link to="/billing" className="mt-6 inline-block">
            <Button>
              <CreditCard className="size-4" aria-hidden />
              {t("blocked.renew")}
            </Button>
          </Link>
        )
      ) : (
        <p className="mt-6 text-sm font-medium">{t("blocked.askOwner")}</p>
      )}
      {suspended && !nonPayment && <p className="mt-6 text-sm text-muted">{t("blocked.contact")}</p>}
    </Card>
  );
}

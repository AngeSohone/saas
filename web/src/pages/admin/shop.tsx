import {
  type AdminShop,
  type Feature,
  formatMoney,
  type PaymentMethod,
  type Plan,
  type PlanInfo,
  parseAmount,
  type SubscriptionPatch,
  type SuspensionReason,
} from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import {
  ArrowLeft,
  Check,
  CreditCard,
  Megaphone,
  Plus,
  Receipt,
  ShieldAlert,
} from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { SocialChannelsCard } from "@/components/admin-social";
import { useToast } from "@/components/toast";
import { Pagination, usePaged } from "@/components/pagination";
import {
  Badge,
  Button,
  Card,
  CardTitle,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Textarea,
} from "@/components/ui";
import { fieldError } from "@/lib/errors";
import { PRODUCT_TYPES } from "@/lib/product-types";
import {
  useAdminShop,
  useChangeSubscription,
  useIntegrations,
  usePlans,
  useRecordPayment,
  useReinstateShop,
  useRenameShop,
  useSetProductTypes,
  useShopPayments,
  useSuspendShop,
} from "@/lib/queries";
import { PaymentsTable } from "@/pages/billing";
import { ShopId } from "@/components/shop-id";
import { locale } from "@/i18n";
import { cn, formatDate } from "@/lib/utils";
import { countryName, Owners, PlanBadges } from "@/pages/admin/shops";

const PLAN_ORDER: Plan[] = ["starter", "standard", "business"];
const FEATURES: Feature[] = [
  "social.share",
  "social.facebook",
  "social.whatsapp",
  "social.tiktok",
  "payments.spi",
  "payments.stripe",
];
const featureKey = (f: Feature) => f.replace(".", "_");

/** Dates are picked as local calendar days (what the admin sees), stored as instants. */
const localDay = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const toDay = (iso: string | null | undefined) =>
  iso ? localDay(new Date(iso)) : "";
const startOf = (day: string) => new Date(`${day}T00:00:00`).toISOString();
const endOf = (day: string) => new Date(`${day}T23:59:59`).toISOString();
const today = () => localDay(new Date());

function addTo(
  day: string,
  { days = 0, months = 0 }: { days?: number; months?: number },
): string {
  const base = day && day > today() ? day : today();
  const d = new Date(`${base}T12:00:00`);
  d.setMonth(d.getMonth() + months);
  d.setDate(d.getDate() + days);
  return localDay(d);
}

export function AdminShopPage({ shopId }: { shopId: string }) {
  const { t, i18n } = useTranslation();
  const shop = useAdminShop(shopId);
  if (shop.isLoading) return <Spinner />;
  if (!shop.data)
    return (
      <ErrorBanner error={shop.error} onRetry={() => void shop.refetch()} />
    );
  const s = shop.data;

  return (
    <>
      <Link
        to="/admin/shops"
        className="mb-3 inline-flex items-center gap-1 text-sm text-muted hover:text-brand-text"
      >
        <ArrowLeft className="size-4" aria-hidden />
        {t("admin.shops.title")}
      </Link>
      <PageHeader
        title={s.name}
        subtitle={`${countryName(s.country, i18n.language)} · ${t(`admin.shops.market.${s.market}`)} · ${s.currency} · ${t("admin.shops.vat")} ${Number(s.tax_rate) > 0 ? t("admin.shops.vatValue", { rate: Number(s.tax_rate).toLocaleString(i18n.language) }) : t("admin.shops.vatOwner")}`}
        actions={<PlanBadges subscription={s.subscription} />}
      />
      <ShopId id={s.id} />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="flex flex-col gap-6 lg:col-span-2">
          {/* keyed by version: the forms restart from the saved state after each change */}
          <NameCard key={`name-${s.name}`} shop={s} />
          <ProductTypesCard key={`types-${s.product_types.join()}`} shop={s} />
          <PlanCard key={`plan-${s.subscription?.version}`} shop={s} />
          <ShopPaymentsCard shop={s} />
          <FeaturesCard shop={s} />
          <SocialChannelsCard shopId={s.id} />
        </div>
        <div className="flex flex-col gap-6">
          <SuspensionCard key={`susp-${s.subscription?.version}`} shop={s} />
          <Card>
            <CardTitle>{t("admin.shops.owners")}</CardTitle>
            <Owners shop={s} />
          </Card>
          <PaymentsCard key={`pay-${s.subscription?.version}`} shop={s} />
        </div>
      </div>
    </>
  );
}

function ProductTypesCard({ shop }: { shop: AdminShop }) {
  const { t } = useTranslation();
  const toast = useToast();
  const save = useSetProductTypes(shop.id);
  const [types, setTypes] = useState<string[]>(shop.product_types);
  const same = types.length === shop.product_types.length && types.every((x) => shop.product_types.includes(x));

  async function submit(e: FormEvent) {
    e.preventDefault();
    await save.mutateAsync(types);
    toast(t("admin.shops.typesSaved"));
  }

  return (
    <Card>
      <CardTitle>{t("admin.shops.productTypes")}</CardTitle>
      <form className="flex flex-col gap-3" onSubmit={(e) => void submit(e).catch(() => {})}>
        <p className="text-sm text-muted">{t("admin.shops.productTypesHint")}</p>
        <ErrorBanner error={save.error} />
        <div className="flex flex-wrap gap-2" role="group" aria-label={t("admin.shops.productTypes")}>
          {PRODUCT_TYPES.map((pt) => {
            const on = types.includes(pt.id);
            return (
              <button
                key={pt.id}
                type="button"
                aria-pressed={on}
                onClick={() => setTypes((all) => (on ? all.filter((x) => x !== pt.id) : [...all, pt.id]))}
                className={cn(
                  "rounded-full border px-3 py-1 text-sm transition-colors",
                  on ? "border-brand bg-brand-soft font-medium text-brand-text" : "border-line hover:border-brand/50",
                )}
              >
                {t(`products.generator.types.${pt.id}`)}
              </button>
            );
          })}
        </div>
        <div>
          <Button type="submit" disabled={same} loading={save.isPending}>
            {t("admin.shops.rename.save")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function NameCard({ shop }: { shop: AdminShop }) {
  const { t } = useTranslation();
  const toast = useToast();
  const rename = useRenameShop(shop.id);
  const [name, setName] = useState(shop.name);
  const changed = name.trim() !== "" && name.trim() !== shop.name;

  async function submit(e: FormEvent) {
    e.preventDefault();
    await rename.mutateAsync(name.trim());
    toast(t("admin.shops.rename.saved"));
  }

  return (
    <Card>
      <CardTitle>{t("admin.shops.rename.title")}</CardTitle>
      <form
        className="flex flex-col gap-3 sm:flex-row sm:items-end"
        onSubmit={(e) => void submit(e).catch(() => {})}
      >
        <div className="flex-1">
          <Field
            label={t("admin.shops.rename.label")}
            hint={t("admin.shops.rename.hint", { slug: shop.slug })}
            error={fieldError(rename.error, "name")}
          >
            {(p) => (
              <Input
                {...p}
                value={name}
                maxLength={120}
                required
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </Field>
        </div>
        <Button type="submit" disabled={!changed} loading={rename.isPending}>
          {t("admin.shops.rename.save")}
        </Button>
      </form>
      <ErrorBanner error={rename.error} />
    </Card>
  );
}

function PlanCard({ shop }: { shop: AdminShop }) {
  const { t } = useTranslation();
  const toast = useToast();
  const plans = usePlans();
  const change = useChangeSubscription(shop);
  const sub = shop.subscription;
  const [plan, setPlan] = useState<Plan>(sub?.plan ?? "starter");
  const [demoEnd, setDemoEnd] = useState(toDay(sub?.trial_ends_at));
  const [periodStart, setPeriodStart] = useState(
    toDay(sub?.period_start) || today(),
  );
  const [periodEnd, setPeriodEnd] = useState(toDay(sub?.period_end));
  const paid = plan !== "starter";
  const end = paid ? periodEnd : demoEnd;
  const setEnd = paid ? setPeriodEnd : setDemoEnd;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const body: SubscriptionPatch = paid
      ? {
          plan,
          period_start: startOf(periodStart),
          period_end: endOf(periodEnd),
        }
      : { plan, trial_ends_at: endOf(demoEnd) };
    await change.mutateAsync(body);
    toast(t("admin.subscription.saved"));
  }

  const limit = (n: number | null | undefined) =>
    n == null ? t("admin.subscription.unlimited") : String(n);
  const byPlan = new Map(
    (plans.data ?? []).map((p) => [p.plan, p] as [Plan, PlanInfo]),
  );

  return (
    <Card>
      <CardTitle>{t("admin.subscription.title")}</CardTitle>
      <form
        className="flex flex-col gap-5"
        onSubmit={(e) => void submit(e).catch(() => {})}
      >
        <ErrorBanner error={change.error} />
        <div
          role="radiogroup"
          aria-label={t("admin.shops.plan")}
          className="grid gap-3 sm:grid-cols-3"
        >
          {PLAN_ORDER.map((p) => {
            const info = byPlan.get(p);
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
                  selected
                    ? "border-brand bg-brand-soft ring-2 ring-brand/30"
                    : "border-line hover:border-brand/50",
                )}
              >
                {selected && (
                  <Check
                    className="absolute right-3 top-3 size-4 text-brand-text"
                    aria-hidden
                  />
                )}
                <div className="font-display font-semibold">
                  {t(`admin.plans.${p}`)}
                </div>
                {info && (
                  <div className="mt-1 text-xs text-muted">
                    {(() => {
                      const own = (info.prices ?? []).find(
                        (m) => m.currency === shop.currency,
                      );
                      return own ? (
                        <div className="mb-1 text-sm font-semibold text-ink">
                          {t("admin.plansPage.monthly", {
                            price: formatMoney(own, locale()),
                          })}
                        </div>
                      ) : null;
                    })()}
                    {t("admin.subscription.limits", {
                      users: limit(info.max_users),
                      products: limit(info.max_products),
                    })}
                    {info.trial_days ? (
                      <div>
                        {t("admin.subscription.trialDays", {
                          count: info.trial_days,
                        })}
                      </div>
                    ) : null}
                  </div>
                )}
              </button>
            );
          })}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          {paid && (
            <Field label={t("admin.subscription.periodStart")}>
              {(p) => (
                <Input
                  {...p}
                  type="date"
                  required
                  value={periodStart}
                  onChange={(e) => setPeriodStart(e.target.value)}
                />
              )}
            </Field>
          )}
          <Field
            label={t(
              paid
                ? "admin.subscription.periodEnd"
                : "admin.subscription.demoEnds",
            )}
            error={fieldError(
              change.error,
              paid ? "period_end" : "trial_ends_at",
            )}
          >
            {(p) => (
              <Input
                {...p}
                type="date"
                required
                min={paid ? periodStart : undefined}
                value={end}
                onChange={(e) => setEnd(e.target.value)}
              />
            )}
          </Field>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm text-muted">
            {t("admin.subscription.quick")}
          </span>
          {paid ? (
            <>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => setEnd(addTo(end, { months: 1 }))}
              >
                {t("admin.subscription.plus1m")}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => setEnd(addTo(end, { months: 12 }))}
              >
                {t("admin.subscription.plus1y")}
              </Button>
            </>
          ) : (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => setEnd(addTo(end, { days: 30 }))}
            >
              {t("admin.subscription.plus30")}
            </Button>
          )}
        </div>
        <div className="flex justify-end">
          <Button
            type="submit"
            loading={change.isPending}
            disabled={!end || (paid && !periodStart)}
          >
            {t("admin.subscription.save")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

type Choice = "plan" | "on" | "off";

function FeaturesCard({ shop }: { shop: AdminShop }) {
  const { t } = useTranslation();
  const change = useChangeSubscription(shop);
  const sub = shop.subscription;
  if (!sub) return null;
  const effective = new Set(sub.features);
  const choiceOf = (f: Feature): Choice =>
    f in sub.overrides ? (sub.overrides[f] ? "on" : "off") : "plan";
  const set = (f: Feature, c: Choice) =>
    change.mutate({
      features: { [f]: c === "plan" ? null : c === "on" },
    } as SubscriptionPatch);

  return (
    <Card>
      <CardTitle>
        <span className="inline-flex items-center gap-2">
          <Megaphone className="size-5 text-brand-text" aria-hidden />
          {t("admin.features.title")}
        </span>
      </CardTitle>
      <p className="-mt-2 mb-4 text-sm text-muted">
        {t("admin.features.subtitle")}
      </p>
      <ErrorBanner error={change.error} />
      <ul className="divide-y divide-line">
        {FEATURES.filter(
          (f) =>
            f !==
            (shop.market === "uemoa" ? "payments.stripe" : "payments.spi"),
        ).map((f) => {
          const current = choiceOf(f);
          return (
            <li
              key={f}
              className="flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0">
                <div className="font-medium">
                  {t(`admin.features.names.${featureKey(f)}`)}
                </div>
                <div className="mt-0.5 flex items-center gap-2 text-xs">
                  <Badge tone={effective.has(f) ? "brand" : "neutral"}>
                    {t(
                      effective.has(f)
                        ? "admin.features.effective"
                        : "admin.features.notEffective",
                    )}
                  </Badge>
                  {f.startsWith("payments.") && (
                    <span className="text-muted">
                      {t("admin.features.paymentNote")}
                    </span>
                  )}
                </div>
              </div>
              <div
                role="radiogroup"
                aria-label={t(`admin.features.names.${featureKey(f)}`)}
                className="inline-flex shrink-0 self-start rounded-md border border-line p-0.5 sm:self-auto"
              >
                {(["plan", "on", "off"] as const).map((c) => (
                  <button
                    key={c}
                    type="button"
                    role="radio"
                    aria-checked={current === c}
                    disabled={change.isPending}
                    onClick={() => current !== c && set(f, c)}
                    className={cn(
                      "rounded px-3 py-1.5 text-sm transition-colors disabled:opacity-60",
                      current === c
                        ? c === "off"
                          ? "bg-danger-soft font-medium text-danger"
                          : "bg-brand text-ink font-medium"
                        : "text-muted hover:bg-canvas",
                    )}
                  >
                    {t(`admin.features.${c}`)}
                  </button>
                ))}
              </div>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

/** One click: SPI for UEMOA shops, Stripe elsewhere (ADR-0010), with the shop's id at the provider. */
function PaymentsCard({ shop }: { shop: AdminShop }) {
  const { t } = useTranslation();
  const toast = useToast();
  const change = useChangeSubscription(shop);
  const integrations = useIntegrations();
  const sub = shop.subscription;
  const spi = shop.market === "uemoa";
  const enabled = spi
    ? !!sub?.payments.spi_enabled
    : !!sub?.payments.stripe_enabled;
  const saved =
    (spi ? sub?.payments.spi_merchant_id : sub?.payments.stripe_account_id) ??
    "";
  const pending = spi
    ? !!sub?.payments.spi_pending
    : !!sub?.payments.stripe_pending;
  const [accountId, setAccountId] = useState(saved);
  const platform = integrations.data?.find(
    (i) => i.provider === (spi ? "spi" : "stripe"),
  );
  if (!sub) return null;

  const send = async (on: boolean) => {
    const id = accountId.trim();
    const sw = { enabled: on, account_id: id && id !== saved ? id : undefined };
    await change.mutateAsync(spi ? { spi: sw } : { stripe: sw });
    toast(t("admin.payments.saved"));
  };

  return (
    <Card>
      <CardTitle
        action={
          <Badge tone={enabled ? "brand" : pending ? "warning" : "neutral"}>
            {t(
              enabled
                ? "admin.payments.enabled"
                : pending
                  ? "admin.payments.pending"
                  : "admin.payments.disabled",
            )}
          </Badge>
        }
      >
        <span className="inline-flex items-center gap-2">
          <CreditCard className="size-5 text-brand-text" aria-hidden />
          {t(`admin.providers.${spi ? "spi" : "stripe"}.name`)}
        </span>
      </CardTitle>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          void send(!enabled).catch(() => {});
        }}
      >
        <p className="text-sm text-muted">
          {t(spi ? "admin.payments.spiHint" : "admin.payments.stripeHint")}
        </p>
        {pending && (
          <p className="rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
            {t("admin.payments.pendingBody", {
              date: formatDate(sub.payments.submitted_at, locale()),
            })}
          </p>
        )}
        {platform && !platform.enabled && (
          <p className="rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
            {t("admin.payments.platformOff", {
              name: t(`admin.providers.${platform.provider}.name`),
            })}
          </p>
        )}
        <ErrorBanner error={change.error} />
        <Field
          label={t(spi ? "admin.payments.spiId" : "admin.payments.stripeId")}
          error={fieldError(
            change.error,
            spi ? "spi_merchant_id" : "stripe_account_id",
          )}
        >
          {(p) => (
            <Input
              {...p}
              value={accountId}
              placeholder={spi ? "MERCH-SN-0042" : "acct_1A2b3C4d5E6f"}
              onChange={(e) => setAccountId(e.target.value)}
            />
          )}
        </Field>
        <div className="flex flex-wrap justify-end gap-2">
          {enabled && accountId.trim() !== saved && (
            <Button
              type="button"
              variant="secondary"
              loading={change.isPending}
              onClick={() => void send(true).catch(() => {})}
            >
              {t("common.save")}
            </Button>
          )}
          <Button
            type="submit"
            variant={enabled ? "danger" : "primary"}
            loading={change.isPending}
            disabled={!enabled && !accountId.trim()}
          >
            {t(
              enabled
                ? "admin.payments.disable"
                : pending
                  ? "admin.payments.approve"
                  : "admin.payments.enable",
            )}
          </Button>
        </div>
      </form>
    </Card>
  );
}

/** Open, blocked because the plan expired (automatic), or suspended by an admin, with the way back. */
function SuspensionCard({ shop }: { shop: AdminShop }) {
  const { t } = useTranslation();
  const toast = useToast();
  const suspend = useSuspendShop(shop.id);
  const reinstate = useReinstateShop(shop.id);
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<SuspensionReason>("non_payment");
  const [note, setNote] = useState("");
  const sub = shop.subscription;
  if (!sub) return null;
  const suspension = sub.suspension;
  const state = suspension
    ? "suspended"
    : sub.status === "expired"
      ? "expired"
      : "open";
  const tone = {
    open: "brand",
    expired: "danger",
    suspended: "danger",
  } as const;

  return (
    <Card>
      <CardTitle
        action={
          <Badge tone={tone[state]}>
            {t(`admin.suspension.state.${state}`)}
          </Badge>
        }
      >
        <span className="inline-flex items-center gap-2">
          <ShieldAlert className="size-5 text-brand-text" aria-hidden />
          {t("admin.suspension.title")}
        </span>
      </CardTitle>
      <ErrorBanner error={suspend.error ?? reinstate.error} />
      {state === "expired" && (
        <p className="text-sm text-muted">
          {t("admin.suspension.expiredHint")}
        </p>
      )}
      {suspension && (
        <div className="flex flex-col gap-2 text-sm">
          <p>
            {t(`admin.suspension.reasons.${suspension.reason}`)} ·{" "}
            <span className="text-muted">
              {t("admin.suspension.since", {
                date: formatDate(suspension.since, locale()),
              })}
            </span>
          </p>
          {suspension.note && (
            <p className="rounded-md bg-canvas px-3 py-2">{suspension.note}</p>
          )}
          <p className="text-muted">
            {t(`admin.suspension.liftHint.${suspension.reason}`)}
          </p>
          <Button
            variant="secondary"
            loading={reinstate.isPending}
            onClick={() =>
              void reinstate
                .mutateAsync()
                .then(() => toast(t("admin.suspension.reinstated")))
                .catch(() => {})
            }
          >
            {t("admin.suspension.reinstate")}
          </Button>
        </div>
      )}
      {!suspension &&
        (open ? (
          <form
            className="mt-2 flex flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              void suspend
                .mutateAsync({ reason, note: note.trim() || undefined })
                .then(() => {
                  setOpen(false);
                  toast(t("admin.suspension.suspended"));
                })
                .catch(() => {});
            }}
          >
            <Field
              label={t("admin.suspension.reason")}
              hint={t(`admin.suspension.liftHint.${reason}`)}
            >
              {(p) => (
                <Select
                  {...p}
                  value={reason}
                  onChange={(e) =>
                    setReason(e.target.value as SuspensionReason)
                  }
                >
                  <option value="non_payment">
                    {t("admin.suspension.reasons.non_payment")}
                  </option>
                  <option value="other">
                    {t("admin.suspension.reasons.other")}
                  </option>
                </Select>
              )}
            </Field>
            <Field
              label={t("admin.suspension.note")}
              hint={t("admin.suspension.noteHint")}
              optional
            >
              {(p) => (
                <Textarea
                  {...p}
                  rows={3}
                  maxLength={500}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
              )}
            </Field>
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="secondary"
                onClick={() => setOpen(false)}
              >
                {t("common.cancel")}
              </Button>
              <Button
                type="submit"
                variant="danger"
                loading={suspend.isPending}
              >
                {t("admin.suspension.suspend")}
              </Button>
            </div>
          </form>
        ) : (
          <Button
            variant="secondary"
            className="mt-3 w-full"
            onClick={() => setOpen(true)}
          >
            {t("admin.suspension.suspend")}
          </Button>
        ))}
    </Card>
  );
}

const METHODS: PaymentMethod[] = [
  "mobile_money",
  "bank_transfer",
  "cash",
  "spi",
  "stripe",
];

/** Record money received outside the app: extends the plan and reopens a shop blocked for non-payment. */
function ShopPaymentsCard({ shop }: { shop: AdminShop }) {
  const { t } = useTranslation();
  const toast = useToast();
  const payments = useShopPayments(shop.id);
  const record = useRecordPayment(shop.id);
  const paged = usePaged(payments.data);
  const [open, setOpen] = useState(false);
  const [plan, setPlan] = useState<Plan>(
    shop.subscription?.plan === "business" ? "business" : "standard",
  );
  const [months, setMonths] = useState("12");
  const [method, setMethod] = useState<PaymentMethod>("mobile_money");
  const [reference, setReference] = useState("");
  const [amount, setAmount] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const typed = amount.trim() ? parseAmount(amount, shop.currency) : null;
    await record.mutateAsync({
      plan,
      months: Number(months),
      method,
      reference: reference.trim() || undefined,
      amount:
        typed === null ? undefined : { amount: typed, currency: shop.currency },
    });
    setOpen(false);
    setReference("");
    setAmount("");
    toast(
      t("admin.billing.recorded"),
      "success",
      t("admin.billing.recordedBody"),
    );
  }

  return (
    <Card>
      <CardTitle
        action={
          !open && (
            <Button size="sm" onClick={() => setOpen(true)}>
              <Plus className="size-4" aria-hidden />
              {t("admin.billing.record")}
            </Button>
          )
        }
      >
        <span className="inline-flex items-center gap-2">
          <Receipt className="size-5 text-brand-text" aria-hidden />
          {t("admin.billing.title")}
        </span>
      </CardTitle>
      {open && (
        <form
          className="mb-5 flex flex-col gap-4 rounded-lg border border-line p-4"
          onSubmit={(e) => void submit(e).catch(() => {})}
        >
          <ErrorBanner error={record.error} />
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label={t("admin.billing.plan")}>
              {(p) => (
                <Select
                  {...p}
                  value={plan}
                  onChange={(e) => setPlan(e.target.value as Plan)}
                >
                  <option value="standard">{t("admin.plans.standard")}</option>
                  <option value="business">{t("admin.plans.business")}</option>
                </Select>
              )}
            </Field>
            <Field label={t("admin.billing.months")}>
              {(p) => (
                <Input
                  {...p}
                  type="number"
                  min={1}
                  max={24}
                  required
                  value={months}
                  onChange={(e) => setMonths(e.target.value)}
                />
              )}
            </Field>
            <Field label={t("admin.billing.method")}>
              {(p) => (
                <Select
                  {...p}
                  value={method}
                  onChange={(e) => setMethod(e.target.value as PaymentMethod)}
                >
                  {METHODS.map((m) => (
                    <option key={m} value={m}>
                      {t(`admin.billing.methods.${m}`)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label={`${t("admin.billing.amount")} (${shop.currency})`}
              hint={t("admin.billing.amountHint")}
              optional
            >
              {(p) => (
                <Input
                  {...p}
                  inputMode="decimal"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                />
              )}
            </Field>
            <Field
              label={t("admin.billing.reference")}
              hint={t("admin.billing.referenceHint")}
              optional
            >
              {(p) => (
                <Input
                  {...p}
                  maxLength={120}
                  value={reference}
                  onChange={(e) => setReference(e.target.value)}
                />
              )}
            </Field>
          </div>
          <div className="flex justify-end gap-2">
            <Button
              type="button"
              variant="secondary"
              onClick={() => setOpen(false)}
            >
              {t("common.cancel")}
            </Button>
            <Button type="submit" loading={record.isPending}>
              {t("admin.billing.save")}
            </Button>
          </div>
        </form>
      )}
      <ErrorBanner error={payments.error} />
      {payments.isLoading ? (
        <Spinner />
      ) : !payments.data?.length ? (
        <p className="text-sm text-muted">{t("admin.billing.empty")}</p>
      ) : (
        <>
          <PaymentsTable payments={paged.items} />
          <Pagination {...paged.pagination} />
        </>
      )}
    </Card>
  );
}

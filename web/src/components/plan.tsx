import type { Feature } from "@gnango/api-client";
import { AlertTriangle, Banknote, Clock, ShieldCheck, Sparkles } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Badge, Button, Card, CardTitle, ErrorBanner, Field, Input } from "@/components/ui";
import { fieldError } from "@/lib/errors";
import { locale } from "@/i18n";
import {
  useMySubscription,
  useStartStripeOnboarding,
  useSubmitPayoutAccount,
} from "@/lib/queries";
import { formatDate } from "@/lib/utils";
import { useShop } from "@/shop";

const DAY = 86_400_000;
const STATUS_TONE = { trial: "warning", active: "brand", expired: "danger", suspended: "danger" } as const;

function useSubscription() {
  const shop = useShop();
  return useMySubscription(!!shop.current && shop.can("account.shop.read"));
}

/** Above every shop page: the demo is ending, or the plan has expired (data kept, options paused). */
export function PlanBanner() {
  const { t } = useTranslation();
  const sub = useSubscription().data;
  if (!sub) return null;
  if (sub.blocked) return null; // the guard shows the full blocked page
  if (sub.status === "expired") {
    return (
      <div role="alert" className="mb-6 flex items-start gap-3 rounded-lg bg-danger-soft px-4 py-3 text-danger">
        <AlertTriangle className="mt-0.5 size-5 shrink-0" aria-hidden />
        <p>{t("settings.expiredBanner")}</p>
      </div>
    );
  }
  const left = sub.ends_at ? Math.ceil((Date.parse(sub.ends_at) - Date.now()) / DAY) : null;
  if (sub.status !== "trial" || left === null || left > 7) return null;
  return (
    <div role="status" className="mb-6 flex items-start gap-3 rounded-lg bg-warning-soft px-4 py-3 text-warning">
      <Sparkles className="mt-0.5 size-5 shrink-0" aria-hidden />
      <p>{t("settings.trialBanner", { count: Math.max(left, 0) })}</p>
    </div>
  );
}

/** Settings: the shop's plan, its period and the options it includes (read-only, admins change it). */
export function SubscriptionCard() {
  const { t } = useTranslation();
  const sub = useSubscription().data;
  if (!sub) return null;
  return (
    <Card className="mb-6">
      <CardTitle action={<Badge tone={STATUS_TONE[sub.status]}>{t(`admin.subscription.status.${sub.status}`)}</Badge>}>
        {t("settings.plan")}
      </CardTitle>
      <div className="font-display text-2xl font-semibold">{t(`admin.plans.${sub.plan}`)}</div>
      {sub.ends_at && <p className="text-sm text-muted">{t("settings.planEnds", { date: formatDate(sub.ends_at, locale()) })}</p>}
      <h3 className="mb-2 mt-4 text-sm font-medium">{t("settings.features")}</h3>
      <ul className="flex flex-wrap gap-2">
        {sub.features.map((f: Feature) => (
          <li key={f}>
            <Badge tone="brand">{t(`admin.features.names.${f.replace(".", "_")}`)}</Badge>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/**
 * Owners: where Gnango pays the shop. SPI merchant id in the UEMOA, Stripe connected account elsewhere.
 * The owner is in charge: a new or changed account is confirmed by the owner from the emailed link, with no
 * admin check (a hijacked session cannot redirect the money alone).
 */
export function PayoutCard() {
  const shop = useShop();
  const sub = useSubscription().data;
  if (!sub || !shop.can("account.payouts.manage")) return null;
  return <PayoutForm key={sub.version} subscription={sub} />;
}

function PayoutForm({ subscription: sub }: { subscription: NonNullable<ReturnType<typeof useMySubscription>["data"]> }) {
  const { t } = useTranslation();
  const toast = useToast();
  const submit = useSubmitPayoutAccount();
  const startStripe = useStartStripeOnboarding();
  const p = sub.payments;
  const spi = p.provider === "spi";
  const saved = (spi ? p.spi_merchant_id : p.stripe_account_id) ?? "";
  const enabled = spi ? p.spi_enabled : p.stripe_enabled;
  const pending = spi ? p.spi_pending : p.stripe_pending;
  const [value, setValue] = useState(saved);
  const changed = value.trim() !== saved;
  const state = enabled ? "active" : pending ? "pending" : "none";
  const tone = { active: "brand", pending: "warning", none: "neutral" } as const;
  const Icon = { active: ShieldCheck, pending: Clock, none: Banknote }[state];

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    await submit.mutateAsync({ version: sub.version, accountId: value.trim() });
    toast(t("payout.saved"), "success", t("payout.savedBody"));
  }

  return (
    <Card className="mb-6">
      <CardTitle action={<Badge tone={tone[state]}>{t(`payout.state.${state}`)}</Badge>}>
        <span className="inline-flex items-center gap-2">
          <Icon className="size-5 text-brand-text" aria-hidden />
          {t("payout.title")}
        </span>
      </CardTitle>
      <p className="-mt-2 mb-4 text-sm text-muted">{t(spi ? "payout.spiHint" : "payout.stripeHint")}</p>
      {state === "pending" && (
        <p className="mb-4 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
          {t("payout.pendingBody", { date: formatDate(p.submitted_at, locale()) })}
        </p>
      )}
      {!spi && !enabled && (
        <div className="mb-4 flex flex-col gap-2 rounded-md bg-brand-soft px-3 py-3 text-sm">
          <p>{t("payout.stripeStartHint")}</p>
          <div>
            <Button loading={startStripe.isPending} onClick={() => startStripe.mutate()}>
              {t(p.stripe_account_id ? "payout.stripeResume" : "payout.stripeStart")}
            </Button>
          </div>
          <ErrorBanner error={startStripe.error} />
        </div>
      )}
      <form className="flex flex-col gap-4 sm:flex-row sm:items-end" onSubmit={(e) => void onSubmit(e).catch(() => {})}>
        <Field
          className="flex-1"
          label={t(spi ? "payout.spiLabel" : "payout.stripeLabel")}
          error={fieldError(submit.error, "account_id") ?? fieldError(submit.error, spi ? "spi_merchant_id" : "stripe_account_id")}
          hint={enabled && changed ? t("payout.changeWarning") : undefined}
        >
          {(props) => (
            <Input
              {...props}
              required
              minLength={3}
              maxLength={120}
              autoComplete="off"
              spellCheck={false}
              value={value}
              placeholder={spi ? "MERCH-CI-0042" : "acct_1A2b3C4d5E6f"}
              onChange={(e) => setValue(e.target.value)}
            />
          )}
        </Field>
        <Button type="submit" loading={submit.isPending} disabled={!value.trim() || !changed}>
          {t(saved ? "payout.update" : "payout.submit")}
        </Button>
      </form>
      <div className="mt-3">
        <ErrorBanner error={submit.isError && !fieldError(submit.error, "account_id") ? submit.error : null} />
      </div>
    </Card>
  );
}

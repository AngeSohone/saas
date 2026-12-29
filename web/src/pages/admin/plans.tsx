import {
  amountToInput,
  type Currency,
  type Feature,
  formatMoney,
  parseAmount,
  type Plan,
  type PlanInfo,
} from "@gnango/api-client";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  CardTitle,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Spinner,
} from "@/components/ui";
import { locale } from "@/i18n";
import { usePlans, useUpdatePlan } from "@/lib/queries";

const ORDER: Plan[] = ["starter", "standard", "business"];
const FEATURES: Feature[] = [
  "social.share",
  "social.facebook",
  "social.whatsapp",
  "social.tiktok",
  "payments.spi",
  "payments.stripe",
  "analytics",
];
const PRICED: Currency[] = ["XOF", "EUR", "USD"];

/** Plans: what each one includes and costs. A change applies to every shop on the plan within a minute. */
export function AdminPlansPage() {
  const { t } = useTranslation();
  const plans = usePlans();
  if (plans.isLoading) return <Spinner />;
  const byPlan = new Map((plans.data ?? []).map((p) => [p.plan, p] as [Plan, PlanInfo]));
  return (
    <>
      <PageHeader title={t("admin.plansPage.title")} subtitle={t("admin.plansPage.subtitle")} />
      <ErrorBanner error={plans.error} onRetry={() => void plans.refetch()} />
      <div className="grid gap-6 xl:grid-cols-3">
        {ORDER.map((p) => {
          const info = byPlan.get(p);
          return info ? <PlanEditor key={`${p}-${JSON.stringify(info)}`} info={info} /> : null;
        })}
      </div>
    </>
  );
}

const limitInput = (n: number | null | undefined) => (n == null ? "" : String(n));

function PlanEditor({ info }: { info: PlanInfo }) {
  const { t } = useTranslation();
  const toast = useToast();
  const save = useUpdatePlan(info.plan);
  const free = info.plan === "starter";
  const current = info.prices ?? [];
  const [features, setFeatures] = useState<Set<Feature>>(new Set(info.features));
  const [users, setUsers] = useState(limitInput(info.max_users));
  const [products, setProducts] = useState(limitInput(info.max_products));
  const [storage, setStorage] = useState(limitInput(info.max_storage_mb));
  const [prices, setPrices] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      PRICED.map((c) => {
        const own = current.find((m) => m.currency === c);
        return [c, own ? amountToInput(own.amount, c) : ""];
      }),
    ),
  );
  const [problem, setProblem] = useState<string>();

  const count = (value: string): number | null | "bad" => {
    if (value.trim() === "") return null;
    const n = Number(value);
    return Number.isInteger(n) && n >= 1 ? n : "bad";
  };

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const max_users = count(users);
    const max_products = count(products);
    const max_storage_mb = count(storage);
    if (max_users === "bad" || max_products === "bad" || max_storage_mb === "bad")
      return setProblem(t("admin.plansPage.badLimit"));
    const money = [];
    for (const c of PRICED) {
      if (prices[c]!.trim() === "") continue;
      const amount = parseAmount(prices[c]!, c);
      if (amount === null || amount <= 0) return setProblem(t("admin.plansPage.badPrice", { currency: c }));
      money.push({ amount, currency: c });
    }
    if (!free && money.length === 0) return setProblem(t("admin.plansPage.needPrice"));
    setProblem(undefined);
    await save.mutateAsync({ features: [...features], max_users, max_products, max_storage_mb, prices: money });
    toast(t("admin.plansPage.saved"));
  }

  return (
    <Card>
      <CardTitle>
        {t(`admin.plans.${info.plan}`)}
        {free && info.trial_days ? (
          <span className="ml-2">
            <Badge>{t("admin.subscription.trialDays", { count: info.trial_days })}</Badge>
          </span>
        ) : null}
      </CardTitle>
      <form className="flex flex-col gap-5" onSubmit={(e) => void submit(e).catch(() => {})}>
        <ErrorBanner error={save.error} />
        {problem && (
          <p role="alert" className="text-sm text-danger">
            {problem}
          </p>
        )}
        <fieldset className="flex flex-col gap-3">
          <legend className="mb-1 text-sm font-medium">{t("admin.plansPage.price")}</legend>
          {free ? (
            <p className="text-sm text-muted">{t("admin.plansPage.free")}</p>
          ) : (
            PRICED.map((c) => (
              <Field key={c} label={`${t("admin.plansPage.perMonth")} (${c})`} optional>
                {(p) => (
                  <Input
                    {...p}
                    inputMode="decimal"
                    value={prices[c]}
                    onChange={(e) => setPrices({ ...prices, [c]: e.target.value })}
                  />
                )}
              </Field>
            ))
          )}
          {!free && (
            <p className="text-xs text-muted">
              {t("admin.plansPage.priceHint")}{" "}
              {current.length > 0 && current.map((m) => formatMoney(m, locale())).join(" · ")}
            </p>
          )}
        </fieldset>
        <fieldset className="grid gap-3 sm:grid-cols-2">
          <legend className="mb-1 text-sm font-medium">{t("admin.plansPage.limits")}</legend>
          <Field label={t("admin.plansPage.maxUsers")} hint={t("admin.plansPage.unlimitedHint")} optional>
            {(p) => <Input {...p} type="number" min={1} value={users} onChange={(e) => setUsers(e.target.value)} />}
          </Field>
          <Field label={t("admin.plansPage.maxProducts")} hint={t("admin.plansPage.unlimitedHint")} optional>
            {(p) => (
              <Input {...p} type="number" min={1} value={products} onChange={(e) => setProducts(e.target.value)} />
            )}
          </Field>
          <Field label={t("admin.plansPage.maxStorage")} hint={t("admin.plansPage.storageHint")} optional>
            {(p) => (
              <Input {...p} type="number" min={1} value={storage} onChange={(e) => setStorage(e.target.value)} />
            )}
          </Field>
        </fieldset>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium">{t("admin.plansPage.included")}</legend>
          {FEATURES.map((f) => (
            <label key={f} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={features.has(f)}
                onChange={(e) => {
                  const next = new Set(features);
                  if (e.target.checked) next.add(f);
                  else next.delete(f);
                  setFeatures(next);
                }}
              />
              {t(`admin.features.names.${f.replace(".", "_")}`)}
            </label>
          ))}
        </fieldset>
        <Button type="submit" loading={save.isPending}>
          {t("common.save")}
        </Button>
      </form>
    </Card>
  );
}

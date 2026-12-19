import {
  type AdminShop,
  type Country,
  type Currency,
  type Market,
  type Subscription,
} from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { Copy, Plus, Search, Store } from "lucide-react";
import { type FormEvent, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { Pagination, usePaged } from "@/components/pagination";
import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Dialog,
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
import { CopyId } from "@/components/shop-id";
import { locale } from "@/i18n";
import { PRODUCT_TYPES } from "@/lib/product-types";
import { fieldError } from "@/lib/errors";
import { useAdminShops, useCountries, useOpenShop } from "@/lib/queries";
import { useDebounced } from "@/lib/use-debounced";
import { cn, formatDate } from "@/lib/utils";

export function countryName(code: string, lng: string): string {
  try {
    return new Intl.DisplayNames([lng], { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

export const STATUS_TONE = {
  trial: "warning",
  active: "brand",
  expired: "danger",
  suspended: "danger",
} as const;

export function PlanBadges({
  subscription,
}: {
  subscription: Subscription | null | undefined;
}) {
  const { t } = useTranslation();
  if (!subscription) return <Badge>{t("admin.shops.noSubscription")}</Badge>;
  return (
    <span className="inline-flex flex-wrap gap-1.5">
      <Badge tone="brand">{t(`admin.plans.${subscription.plan}`)}</Badge>
      <Badge tone={STATUS_TONE[subscription.status]}>
        {t(`admin.subscription.status.${subscription.status}`)}
      </Badge>
      {(subscription.payments.spi_pending ||
        subscription.payments.stripe_pending) && (
        <Badge tone="warning">{t("admin.payments.toCheck")}</Badge>
      )}
    </span>
  );
}

/** Platform admins: every shop, with its owners and plan; opening a shop invites its owner. */
export function ShopsPage() {
  const { t, i18n } = useTranslation();
  const [q, setQ] = useState("");
  const query = useDebounced(q.trim(), 250);
  const shops = useAdminShops(query);
  const paged = usePaged(shops.data, query);
  const [opening, setOpening] = useState(false);

  return (
    <>
      <PageHeader
        title={t("admin.shops.title")}
        subtitle={t("admin.shops.subtitle")}
        actions={
          <Button onClick={() => setOpening(true)}>
            <Plus className="size-4" aria-hidden />
            {t("admin.shops.open")}
          </Button>
        }
      />
      <div className="relative mb-4 max-w-md">
        <Search
          className="pointer-events-none absolute left-3 top-3.5 size-4 text-muted"
          aria-hidden
        />
        <Input
          type="search"
          className="pl-9"
          aria-label={t("admin.shops.search")}
          placeholder={t("admin.shops.search")}
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      <ErrorBanner error={shops.error} onRetry={() => void shops.refetch()} />
      {shops.isLoading ? (
        <Spinner />
      ) : !shops.data?.length ? (
        <EmptyState>
          {query ? t("common.noResults") : t("admin.shops.empty")}
        </EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("common.name")}</Th>
              <Th>{t("admin.shops.owners")}</Th>
              <Th>{t("admin.shops.plan")}</Th>
              <Th>{t("admin.shops.ends")}</Th>
            </tr>
          </thead>
          <tbody>
            {paged.items.map((s) => (
              <tr key={s.id} className="hover:bg-canvas">
                <Td>
                  <Link
                    to="/admin/shops/$shopId"
                    params={{ shopId: s.id }}
                    className="font-medium text-brand-dark hover:underline"
                  >
                    {s.name}
                  </Link>
                  <div className="text-xs text-muted">
                    {countryName(s.country, i18n.language)} · {s.currency}
                  </div>
                  <CopyId id={s.id} />
                </Td>
                <Td>
                  <Owners shop={s} />
                </Td>
                <Td>
                  <PlanBadges subscription={s.subscription} />
                </Td>
                <Td className="whitespace-nowrap text-sm">
                  {formatDate(s.subscription?.ends_at, locale())}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination {...paged.pagination} />
      <OpenShopDialog open={opening} onClose={() => setOpening(false)} />
    </>
  );
}

export function Owners({ shop }: { shop: AdminShop }) {
  const { t } = useTranslation();
  return (
    <div className="text-sm">
      {shop.owners.map((o) => (
        <div key={o}>{o}</div>
      ))}
      {shop.pending_owner && (
        <div className="text-warning">
          {t("admin.shops.pendingOwner", { email: shop.pending_owner })}
        </div>
      )}
      <div className="text-xs text-muted">
        {t("admin.shops.members", { count: shop.members })}
      </div>
    </div>
  );
}

const MARKETS: Market[] = ["uemoa", "europe", "rest_of_world"];

/** Server-provided countries grouped by market, names in the UI language. */
function useCountryGroups(lng: string) {
  const countries = useCountries();
  const groups = useMemo(
    () =>
      MARKETS.map((market) => ({
        market,
        countries: (countries.data ?? [])
          .filter((c) => c.market === market)
          .map((c) => ({ ...c, name: countryName(c.code, lng) }))
          .sort((a, b) => a.name.localeCompare(b.name, lng)),
      })),
    [countries.data, lng],
  );
  const byCode = useMemo(
    () => new Map((countries.data ?? []).map((c) => [c.code, c])),
    [countries.data],
  );
  return { ...countries, groups, byCode };
}

/** Currency, VAT and payout provider a shop in this country starts with. */
export function CountryRules({
  country,
  currency,
}: {
  country: Country;
  currency: Currency;
}) {
  const { t, i18n } = useTranslation();
  const vat = Number(country.tax_rate);
  return (
    <dl
      className="grid grid-cols-3 gap-3 rounded-lg border border-line bg-canvas p-3 text-sm"
      aria-label={t("admin.shops.countryRules")}
    >
      <div>
        <dt className="text-xs text-muted">{t("admin.shops.currency")}</dt>
        <dd className="font-medium">{currency}</dd>
      </div>
      <div>
        <dt className="text-xs text-muted">{t("admin.shops.vat")}</dt>
        <dd className="font-medium">
          {vat > 0
            ? t("admin.shops.vatValue", {
                rate: vat.toLocaleString(i18n.language, {
                  maximumFractionDigits: 2,
                }),
              })
            : t("admin.shops.vatOwner")}
        </dd>
      </div>
      <div>
        <dt className="text-xs text-muted">{t("admin.shops.payout")}</dt>
        <dd className="font-medium">
          {t(`admin.shops.payoutProvider.${country.payout_provider}`)}
        </dd>
      </div>
    </dl>
  );
}

function OpenShopDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation();
  const toast = useToast();
  const create = useOpenShop();
  const [name, setName] = useState("");
  const [country, setCountry] = useState("CI");
  const [currency, setCurrency] = useState<Currency>("XOF");
  const [email, setEmail] = useState("");
  const countries = useCountryGroups(i18n.language);
  const profile = countries.byCode.get(country);

  const pickCountry = (code: string) => {
    setCountry(code);
    const next = countries.byCode.get(code);
    if (next) setCurrency(next.currency);
  };
  const [days, setDays] = useState("30");
  const [types, setTypes] = useState<string[]>([]);
  const link = create.data?.invitation_url;

  const close = () => {
    create.reset();
    setName("");
    setEmail("");
    setDays("30");
    setTypes([]);
    pickCountry("CI");
    onClose();
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    await create.mutateAsync({
      name: name.trim(),
      country,
      currency,
      owner_email: email.trim(),
      trial_days: Number(days),
      plan: "business", // the owner gets every feature for the trial
      product_types: types,
    });
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      title={t("admin.shops.open")}
      footer={
        link ? (
          <Button onClick={close}>{t("common.close")}</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={close}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" form="open-shop" loading={create.isPending}>
              <Store className="size-4" aria-hidden />
              {t("common.create")}
            </Button>
          </>
        )
      }
    >
      {link ? (
        <div className="flex flex-col gap-3">
          <p>{t("admin.shops.created")}</p>
          <code className="break-all rounded-md bg-canvas p-3 text-sm">
            {link}
          </code>
          <Button
            variant="secondary"
            onClick={() =>
              void navigator.clipboard
                .writeText(link)
                .then(() => toast(t("admin.shops.copied")))
            }
          >
            <Copy className="size-4" aria-hidden />
            {t("admin.shops.copy")}
          </Button>
        </div>
      ) : (
        <form
          id="open-shop"
          className="flex flex-col gap-4"
          onSubmit={(e) => void submit(e).catch(() => {})}
        >
          <p className="text-sm text-muted">{t("admin.shops.openHint")}</p>
          <ErrorBanner error={create.error} />
          <Field
            label={t("onboarding.shopName")}
            error={fieldError(create.error, "name")}
          >
            {(p) => (
              <Input
                {...p}
                required
                maxLength={120}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </Field>
          <ErrorBanner
            error={countries.error}
            onRetry={() => void countries.refetch()}
          />
          <Field
            label={t("onboarding.country")}
            hint={t("admin.shops.countryHint")}
            error={fieldError(create.error, "country")}
          >
            {(p) => (
              <Select
                {...p}
                required
                disabled={!countries.data}
                value={country}
                onChange={(e) => pickCountry(e.target.value)}
              >
                {countries.groups.map((g) => (
                  <optgroup
                    key={g.market}
                    label={t(`admin.shops.market.${g.market}`)}
                  >
                    {g.countries.map((c) => (
                      <option key={c.code} value={c.code}>
                        {c.name}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </Select>
            )}
          </Field>
          {profile && profile.currencies.length > 1 && (
            <Field
              label={t("admin.shops.currency")}
              error={fieldError(create.error, "currency")}
            >
              {(p) => (
                <Select
                  {...p}
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value as Currency)}
                >
                  {profile.currencies.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          {profile && <CountryRules country={profile} currency={currency} />}
          <Field
            label={t("admin.shops.ownerEmail")}
            error={fieldError(create.error, "owner_email")}
          >
            {(p) => (
              <Input
                {...p}
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            )}
          </Field>
          <fieldset>
            <legend className="mb-1 text-sm font-medium">{t("admin.shops.productTypes")}</legend>
            <p className="mb-2 text-xs text-muted">{t("admin.shops.productTypesHint")}</p>
            <div className="flex flex-wrap gap-2">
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
          </fieldset>
          <Field label={t("admin.shops.trialDays")}>
            {(p) => (
              <Input
                {...p}
                type="number"
                min={1}
                max={365}
                required
                value={days}
                onChange={(e) => setDays(e.target.value)}
              />
            )}
          </Field>
        </form>
      )}
    </Dialog>
  );
}

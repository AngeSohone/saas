import {
  allowedCurrencies,
  amountToInput,
  type Currency,
  parseAmount,
} from "@gnango/api-client";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { DirectPaymentsCard } from "@/components/direct-payments";
import { OwnSocialAccountsCard } from "@/components/own-social";
import { ShopLogoCard } from "@/components/shop-logo";
import { PayoutCard, SubscriptionCard } from "@/components/plan";
import { useToast } from "@/components/toast";
import {
  Button,
  Card,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
} from "@/components/ui";
import { fieldError } from "@/lib/errors";
import { shopUrl } from "@/lib/shop-host";
import { useShopProfile, useUpdateShop } from "@/lib/queries";
import type { Shop } from "@gnango/api-client";

export function SettingsPage() {
  const shop = useShopProfile();
  const { t } = useTranslation();
  if (shop.isLoading) return <Spinner />;
  if (!shop.data)
    return (
      <ErrorBanner error={shop.error} onRetry={() => void shop.refetch()} />
    );
  return (
    <>
      <PageHeader title={t("settings.title")} />
      <SubscriptionCard />
      <PayoutCard />
      <DirectPaymentsCard key={`pay-${shop.data.version}`} shop={shop.data} />
      <OwnSocialAccountsCard />
      <ShopLogoCard key={`logo-${shop.data.version}`} shop={shop.data} />
      <ShopForm key={shop.data.version} shop={shop.data} />
    </>
  );
}

function ShopForm({ shop }: { shop: Shop }) {
  const { t } = useTranslation();
  const toast = useToast();
  const update = useUpdateShop();
  const [name, setName] = useState(shop.name);
  const [slug, setSlug] = useState(shop.slug);
  const [currency, setCurrency] = useState<Currency>(shop.currency);
  const [taxRate, setTaxRate] = useState(shop.tax_rate);
  const [returnWindow, setReturnWindow] = useState(
    String(shop.return_window_days),
  );
  const [deliveryFee, setDeliveryFee] = useState(
    amountToInput(shop.delivery_fee || null, shop.currency),
  );
  const [freeFrom, setFreeFrom] = useState(
    amountToInput(shop.free_delivery_from, shop.currency),
  );
  const [expressFee, setExpressFee] = useState(
    amountToInput(shop.express_fee, shop.currency),
  );
  const [siret, setSiret] = useState(shop.siret ?? "");
  const currencies = allowedCurrencies(shop.market);
  const feeMinor = deliveryFee.trim() ? parseAmount(deliveryFee, currency) : 0;
  const freeMinor = freeFrom.trim() ? parseAmount(freeFrom, currency) : null;
  const expressMinor = expressFee.trim()
    ? parseAmount(expressFee, currency)
    : null;
  const feesValid =
    feeMinor !== null &&
    (freeMinor === null || freeMinor > 0) &&
    (!expressFee.trim() || (expressMinor !== null && expressMinor > 0));

  async function submit(e: FormEvent) {
    e.preventDefault();
    await update.mutateAsync({
      version: shop.version,
      body: {
        name: name.trim(),
        slug:
          slug.trim().toLowerCase() !== shop.slug
            ? slug.trim().toLowerCase()
            : undefined,
        currency,
        tax_rate: taxRate,
        return_window_days: Number(returnWindow),
        delivery_fee: feeMinor ?? 0,
        free_delivery_from: freeMinor && freeMinor > 0 ? freeMinor : undefined,
        clear_free_delivery: freeMinor === null,
        express_fee:
          expressMinor && expressMinor > 0 ? expressMinor : undefined,
        clear_express: !expressFee.trim(),
        clear_logo: false,
        clear_paypal: false,
        clear_bank: false,
        siret: shop.market === "europe" ? siret.trim() : undefined,
      },
    });
    toast(t("settings.saved"));
  }

  return (
    <Card className="max-w-xl">
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => void submit(e).catch(() => undefined)}
      >
        <ErrorBanner error={update.error} />
        <Field
          label={t("settings.name")}
          error={fieldError(update.error, "name")}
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
        {shop.market === "europe" && (
          <Field
            label={t("settings.siret")}
            hint={t("settings.siretHint")}
            error={fieldError(update.error, "siret")}
          >
            {(p) => (
              <Input
                {...p}
                inputMode="numeric"
                maxLength={20}
                placeholder="732 829 320 00074"
                value={siret}
                onChange={(e) => setSiret(e.target.value)}
              />
            )}
          </Field>
        )}
        <Field
          label={t("settings.slug")}
          hint={
            shopUrl(slug.trim().toLowerCase())
              ? t("settings.slugHint", {
                  url: shopUrl(slug.trim().toLowerCase()),
                })
              : t("settings.slugOff")
          }
          error={fieldError(update.error, "slug")}
        >
          {(p) => (
            <Input
              {...p}
              required
              minLength={3}
              maxLength={40}
              pattern="[a-z0-9]([a-z0-9]|-(?!-))*[a-z0-9]"
              autoComplete="off"
              value={slug}
              onChange={(e) => setSlug(e.target.value.toLowerCase())}
            />
          )}
        </Field>
        <Field label={t("settings.country")}>
          {(p) => <Input {...p} readOnly disabled value={shop.country} />}
        </Field>
        <Field
          label={t("settings.currency")}
          hint={
            currencies.length === 1 ? t("onboarding.currencyFixed") : undefined
          }
        >
          {(p) => (
            <Select
              {...p}
              disabled={currencies.length === 1}
              value={currency}
              onChange={(e) => setCurrency(e.target.value as Currency)}
            >
              {currencies.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label={t("settings.taxRate")}
            error={fieldError(update.error, "tax_rate")}
          >
            {(p) => (
              <Input
                {...p}
                inputMode="decimal"
                value={taxRate}
                onChange={(e) => setTaxRate(e.target.value)}
              />
            )}
          </Field>
          <Field
            label={t("settings.returnWindow")}
            error={fieldError(update.error, "return_window_days")}
          >
            {(p) => (
              <Input
                {...p}
                type="number"
                min={0}
                max={365}
                value={returnWindow}
                onChange={(e) => setReturnWindow(e.target.value)}
              />
            )}
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label={t("settings.deliveryFee", { currency })}
            hint={t("settings.deliveryFeeHint")}
            error={fieldError(update.error, "delivery_fee")}
          >
            {(p) => (
              <Input
                {...p}
                inputMode="decimal"
                value={deliveryFee}
                onChange={(e) => setDeliveryFee(e.target.value)}
              />
            )}
          </Field>
          <Field
            label={t("settings.freeDeliveryFrom", { currency })}
            hint={t("settings.freeDeliveryHint")}
            error={fieldError(update.error, "free_delivery_from")}
            optional
          >
            {(p) => (
              <Input
                {...p}
                inputMode="decimal"
                value={freeFrom}
                onChange={(e) => setFreeFrom(e.target.value)}
              />
            )}
          </Field>
          <Field
            label={t("settings.expressFee", { currency })}
            hint={t("settings.expressFeeHint")}
            error={fieldError(update.error, "express_fee")}
            optional
          >
            {(p) => (
              <Input
                {...p}
                inputMode="decimal"
                value={expressFee}
                onChange={(e) => setExpressFee(e.target.value)}
              />
            )}
          </Field>
        </div>
        <div className="flex justify-end">
          <Button
            type="submit"
            loading={update.isPending}
            disabled={!name.trim() || !feesValid}
          >
            {t("common.save")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

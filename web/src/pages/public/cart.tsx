import { formatMoney, newUuid } from "@gnango/api-client";
import { Link, useNavigate } from "@tanstack/react-router";
import { Check, Lock, Minus, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { PhoneField, usePhone } from "@/components/phone-field";
import { LineThumb } from "@/components/line-thumb";
import {
  Button,
  Card,
  ErrorBanner,
  Field,
  Input,
  PageLoader,
} from "@/components/ui";
import { locale } from "@/i18n";
import { useCart } from "@/lib/cart";
import { fieldError } from "@/lib/errors";
import { EMAIL } from "@/lib/phone";
import { useCatalog, usePlaceOrder } from "@/lib/sales-queries";

import { PublicNotFound } from "./layout";

/** The cart of a shop: the articles picked on the catalogue, then one order for all of them. */
export function CartPage({ shopId }: { shopId: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const catalog = useCatalog(shopId);
  const cart = useCart(shopId);
  const place = usePlaceOrder(shopId);
  const [key] = useState(newUuid);
  const data = catalog.data;
  const phone = usePhone(data?.shop.country);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [address, setAddress] = useState("");
  const [city, setCity] = useState("");
  const [landmark, setLandmark] = useState("");
  const [news, setNews] = useState(false);
  const [option, setOption] = useState<"standard" | "express">("standard");
  const [payMode, setPayMode] = useState<"online" | "delivery">("online");
  if (catalog.isLoading) return <PageLoader />;
  if (!data) return <PublicNotFound />;

  const rows = cart.lines.flatMap((l) => {
    for (const item of data.items) {
      const v = (item.variants ?? []).find(
        (x) => x.variant_id === l.variant_id,
      );
      if (v?.price) return [{ line: l, item, v, price: v.price }];
    }
    return [];
  });
  const total = rows.reduce((n, r) => n + r.price.amount * r.line.quantity, 0);
  const money = (amount: number) =>
    formatMoney(
      { amount, currency: rows[0]?.price.currency ?? "XOF" },
      locale(),
    );
  const units = rows.reduce((n, r) => n + r.line.quantity, 0);
  const chosen = data.express_fee ? option : "standard";
  const fee =
    chosen === "express"
      ? data.express_fee
      : data.delivery_fee &&
          !(data.free_delivery_from && total >= data.free_delivery_from.amount)
        ? data.delivery_fee
        : null;
  const grand = total + (fee?.amount ?? 0);
  const setQuantity = (variantId: string, quantity: number) =>
    cart.set(
      cart.lines
        .map((l) => (l.variant_id === variantId ? { ...l, quantity } : l))
        .filter((l) => l.quantity > 0),
    );
  const typedEmail = email.trim();
  const emailValid = typedEmail ? EMAIL.test(typedEmail) : !data.collects_email;
  const soldOut = rows.some((r) => !r.v.available);
  const valid =
    rows.length > 0 &&
    !soldOut &&
    units <= data.max_units &&
    data.methods.length > 0 &&
    name.trim() &&
    phone.valid &&
    emailValid &&
    address.trim().length >= 3 &&
    city.trim();

  // why the button is grey, in the customer's words
  const missing = [
    !name.trim() && t("cart.need.name"),
    !phone.valid && t("cart.need.phone"),
    !emailValid && t("cart.need.email"),
    address.trim().length < 3 && t("cart.need.address"),
    !city.trim() && t("cart.need.city"),
  ].filter(Boolean) as string[];
  const blocker = soldOut
    ? t("cart.unavailable")
    : units > data.max_units
      ? t("catalogPage.full", { max: data.max_units })
      : data.methods.length === 0
        ? t("cart.noMethods")
        : missing.length > 0
          ? t("cart.missing", { fields: missing.join(", ") })
          : null;

  const submit = () =>
    place.mutate(
      {
        key,
        quantity: 1,
        lines: rows.map((r) => ({
          variant_id: r.line.variant_id,
          quantity: r.line.quantity,
        })),
        name: name.trim(),
        phone: phone.e164,
        email: typedEmail || null,
        language: locale().startsWith("en") ? "en" : "fr",
        channel: "web",
        whatsapp_consent: news,
        delivery_option: chosen,
        pay_on_delivery: data.pay_on_delivery && payMode === "delivery",
        delivery: {
          line: address.trim(),
          city: city.trim(),
          country: data.shop.country ?? null,
          landmark: landmark.trim() || null,
        },
      },
      {
        onSuccess: (order) => {
          cart.clear();
          void navigate({ to: "/o/$token", params: { token: order.token } });
        },
      },
    );

  return (
    <div className="mx-auto flex max-w-xl flex-col gap-5">
      <header>
        <p className="text-sm text-muted">{data.shop.name}</p>
        <h1 className="font-display text-2xl font-semibold">
          {t("cart.title")}
        </h1>
        <Link
          to="/c/$shopId"
          params={{ shopId }}
          search={{ ch: undefined }}
          className="text-sm text-accent"
        >
          {t("cart.back")}
        </Link>
      </header>
      {rows.length === 0 ? (
        <p className="rounded-md bg-surface px-4 py-6 text-center text-sm text-muted">
          {t("cart.empty")}
        </p>
      ) : (
        <>
          <ul className="flex flex-col gap-2">
            {rows.map(({ line, item, v, price }) => (
              <li key={v.variant_id}>
                <Card className="flex items-center gap-3">
                  <LineThumb src={item.image} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{item.name}</p>
                    {(item.variants?.length ?? 0) > 1 && (
                      <p className="text-xs text-muted">{v.label}</p>
                    )}
                    <p className="text-sm tabular-nums">
                      {formatMoney(price, locale())}
                    </p>
                    {!v.available && (
                      <p className="text-xs text-danger">
                        {t("cart.unavailable")}
                      </p>
                    )}
                  </div>
                  <div className="flex items-center gap-1">
                    <Button
                      size="sm"
                      variant="secondary"
                      aria-label={t("cart.less")}
                      disabled={line.quantity <= 1}
                      onClick={() =>
                        setQuantity(v.variant_id, line.quantity - 1)
                      }
                    >
                      <Minus className="size-4" aria-hidden />
                    </Button>
                    <span className="w-7 text-center font-semibold tabular-nums">
                      {line.quantity}
                    </span>
                    <Button
                      size="sm"
                      variant="secondary"
                      aria-label={t("cart.more")}
                      disabled={units >= data.max_units}
                      onClick={() =>
                        setQuantity(v.variant_id, line.quantity + 1)
                      }
                    >
                      <Plus className="size-4" aria-hidden />
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={t("cart.remove", { name: item.name })}
                      onClick={() => setQuantity(v.variant_id, 0)}
                    >
                      <Trash2 className="size-4" aria-hidden />
                    </Button>
                  </div>
                </Card>
              </li>
            ))}
          </ul>
          <Card className="flex flex-col gap-4">
            <h2 className="font-semibold">{t("cart.details")}</h2>
            <Field label={t("storefront.name")}>
              {(p) => (
                <Input
                  {...p}
                  autoComplete="name"
                  maxLength={120}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                />
              )}
            </Field>
            <PhoneField
              phone={phone}
              label={t("storefront.phone")}
              hint={t("storefront.phoneHint")}
              serverError={fieldError(place.error, "phone")}
            />
            <Field
              label={t("storefront.email")}
              hint={data.collects_email ? t("storefront.emailHint") : undefined}
              optional={!data.collects_email}
              error={
                typedEmail && !EMAIL.test(typedEmail)
                  ? t("storefront.emailInvalid")
                  : fieldError(place.error, "email")
              }
            >
              {(p) => (
                <Input
                  {...p}
                  type="email"
                  inputMode="email"
                  autoComplete="email"
                  maxLength={200}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              )}
            </Field>
            <Field
              label={t("delivery.address")}
              hint={t("delivery.addressHint")}
              error={fieldError(place.error, "delivery")}
            >
              {(p) => (
                <Input
                  {...p}
                  autoComplete="street-address"
                  maxLength={200}
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                />
              )}
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("delivery.city")}>
                {(p) => (
                  <Input
                    {...p}
                    autoComplete="address-level2"
                    maxLength={120}
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                  />
                )}
              </Field>
              <Field label={t("delivery.landmark")} optional>
                {(p) => (
                  <Input
                    {...p}
                    maxLength={200}
                    value={landmark}
                    onChange={(e) => setLandmark(e.target.value)}
                  />
                )}
              </Field>
            </div>
            {data.express_fee && (
              <fieldset className="flex flex-col gap-2">
                <legend className="mb-1 text-sm font-medium">
                  {t("delivery.mode")}
                </legend>
                {(["standard", "express"] as const).map((o) => (
                  <label
                    key={o}
                    className="flex cursor-pointer items-center justify-between gap-3 rounded-md border border-line px-3 py-2 text-sm has-[:checked]:border-accent"
                  >
                    <span className="flex items-center gap-2">
                      <input
                        type="radio"
                        name="delivery-option"
                        className="size-4"
                        checked={chosen === o}
                        onChange={() => setOption(o)}
                      />
                      {t(`delivery.${o}`)}
                    </span>
                    <span className="tabular-nums text-muted">
                      {o === "express"
                        ? formatMoney(data.express_fee!, locale())
                        : data.delivery_fee
                          ? formatMoney(data.delivery_fee, locale())
                          : t("delivery.free")}
                    </span>
                  </label>
                ))}
              </fieldset>
            )}
            {data.pay_on_delivery && (
              <fieldset className="flex flex-col gap-2">
                <legend className="mb-1 text-sm font-medium">
                  {t("delivery.payMode")}
                </legend>
                {(["online", "delivery"] as const).map((m) => (
                  <label
                    key={m}
                    className="flex cursor-pointer items-start gap-2 rounded-md border border-line px-3 py-2 text-sm has-[:checked]:border-accent"
                  >
                    <input
                      type="radio"
                      name="pay-mode"
                      className="mt-0.5 size-4"
                      checked={payMode === m}
                      onChange={() => setPayMode(m)}
                    />
                    <span>
                      {t(`delivery.pay.${m}`)}
                      <span className="block text-xs text-muted">
                        {t(`delivery.pay.${m}Hint`)}
                      </span>
                    </span>
                  </label>
                ))}
              </fieldset>
            )}
            <label className="flex items-start gap-2 text-sm text-muted">
              <input
                type="checkbox"
                className="mt-1 size-4"
                checked={news}
                onChange={(e) => setNews(e.target.checked)}
              />
              <span>{t("storefront.news", { shop: data.shop.name })}</span>
            </label>
            <ErrorBanner error={place.error} />
            <section aria-labelledby="cart-pay" className="rounded-md border border-line px-3 py-2 text-sm">
              <h3 id="cart-pay" className="mb-1 font-medium">
                {t("cart.payWith")}
              </h3>
              {data.methods.length === 0 ? (
                <p className="text-danger">{t("cart.noMethods")}</p>
              ) : (
                <ul className="flex flex-col gap-1 text-muted">
                  {data.methods.map((m) => (
                    <li key={m} className="flex items-center gap-2">
                      <Check className="size-4 shrink-0 text-brand-text" aria-hidden />
                      {t(`storefront.methodNames.${m}`)}
                    </li>
                  ))}
                </ul>
              )}
              <p className="mt-1 text-xs text-muted">{t("cart.payNext")}</p>
            </section>
            <div className="flex flex-col gap-1 border-t border-line pt-4">
              <div className="flex justify-between text-sm text-muted">
                <span>{t("common.subtotal")}</span>
                <span className="tabular-nums">{money(total)}</span>
              </div>
              {(data.delivery_fee || data.express_fee) && (
                <div className="flex justify-between text-sm text-muted">
                  <span>
                    {t(
                      chosen === "express"
                        ? "delivery.expressFee"
                        : "delivery.fee",
                    )}
                  </span>
                  <span className="tabular-nums">
                    {fee ? formatMoney(fee, locale()) : t("delivery.free")}
                  </span>
                </div>
              )}
              <div className="flex items-center justify-between">
                <span className="text-sm text-muted">{t("common.total")}</span>
                <span className="text-xl font-semibold tabular-nums">
                  {money(grand)}
                </span>
              </div>
            </div>
            <Button
              className="w-full justify-center gap-2 py-3 text-base font-semibold shadow-md"
              disabled={!valid || place.isPending}
              loading={place.isPending}
              onClick={submit}
            >
              <Lock className="size-4" aria-hidden />
              {t("cart.order")} · {money(grand)}
            </Button>
            {blocker && rows.length > 0 && (
              <p role="status" className="text-center text-sm text-danger">
                {blocker}
              </p>
            )}
            <p className="text-center text-xs text-muted">{t("cart.secure")}</p>
          </Card>
          <Button variant="ghost" size="sm" onClick={() => cart.clear()}>
            {t("cart.clear")}
          </Button>
        </>
      )}
    </div>
  );
}

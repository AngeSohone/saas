import { SaleBadge, SalePrice } from "@/components/sale";
import { ProductReviews } from "@/components/product-reviews";
import {
  formatMoney,
  newUuid,
  type SalePaymentMethod,
  type SalesChannel,
  type Storefront,
} from "@gnango/api-client";
import { useNavigate } from "@tanstack/react-router";
import { ImageOff, Minus, Plus, ShoppingBag } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  Badge,
  Button,
  Card,
  ErrorBanner,
  Field,
  Input,
  PageLoader,
  Select,
} from "@/components/ui";
import { PhoneField, usePhone } from "@/components/phone-field";
import { EMAIL } from "@/lib/phone";
import { locale } from "@/i18n";
import { fieldError } from "@/lib/errors";
import { usePlaceOrder, useStorefront } from "@/lib/sales-queries";
import { cn } from "@/lib/utils";

import { PublicNotFound } from "./layout";

/** Where the customer can say they saw the product (the store is for sales recorded by vendors). */
export const ONLINE_CHANNELS: SalesChannel[] = [
  "facebook",
  "instagram",
  "whatsapp",
  "tiktok",
  "web",
  "other",
];
const NEEDS_ACCOUNT: SalesChannel[] = ["facebook", "instagram", "tiktok"];

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface StorefrontSearch {
  v?: string; // variant
  c?: string; // campaign
  ch?: string; // channel
}

/**
 * The payment page behind the links posted on social networks: `/p/{shop}/{product}?v=&c=`. The customer
 * chooses the variant and quantity, says who they are (phone, name, social account) and orders; the order
 * page then reserves the stock and takes the payment.
 */
export function StorefrontPage({
  shopId,
  productId,
  search,
}: {
  shopId: string;
  productId: string;
  search: StorefrontSearch;
}) {
  const page = useStorefront(shopId, productId);
  if (page.isLoading) return <PageLoader />;
  if (!page.data) return <PublicNotFound />;
  return (
    <>
      <ProductOrder page={page.data} search={search} />
      <div className="mt-6">
        <ProductReviews shopId={shopId} productId={productId} />
      </div>
    </>
  );
}

function ProductOrder({
  page,
  search,
}: {
  page: Storefront;
  search: StorefrontSearch;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const place = usePlaceOrder(page.shop.id);
  const [key] = useState(newUuid); // one order per visit, even if "Commander" is pressed twice
  const [variantId, setVariantId] = useState(
    page.variants.find((v) => v.variant_id === search.v)?.variant_id ??
      page.variants.find((v) => v.available)?.variant_id ??
      page.variants[0]?.variant_id ??
      "",
  );
  const [quantity, setQuantity] = useState(1);
  const [name, setName] = useState("");
  const phone = usePhone(page.shop.country);
  const [email, setEmail] = useState("");
  const [channel, setChannel] = useState<SalesChannel>(
    ONLINE_CHANNELS.includes(search.ch as SalesChannel)
      ? (search.ch as SalesChannel)
      : search.c
        ? "facebook"
        : "web",
  );
  const [handle, setHandle] = useState("");
  const [address, setAddress] = useState("");
  const [city, setCity] = useState("");
  const [landmark, setLandmark] = useState("");
  const [news, setNews] = useState(false); // opt-in to the shop's news on WhatsApp: never pre-ticked
  const [option, setOption] = useState<"standard" | "express">("standard");
  const [payMode, setPayMode] = useState<"online" | "delivery">("online");
  const variant = page.variants.find((v) => v.variant_id === variantId);
  const total = variant?.price
    ? { ...variant.price, amount: variant.price.amount * quantity }
    : null;
  // shown before ordering; the server computes the real fee and adds it to the order
  // express is never free; standard is free above the shop's threshold
  const chosen = page.express_fee ? option : "standard";
  const fee =
    chosen === "express"
      ? page.express_fee
      : page.delivery_fee &&
          total &&
          !(
            page.free_delivery_from &&
            total.amount >= page.free_delivery_from.amount
          )
        ? page.delivery_fee
        : null;
  const grandTotal =
    total && fee ? { ...total, amount: total.amount + fee.amount } : total;
  const needsHandle = NEEDS_ACCOUNT.includes(channel);
  const emailTyped = email.trim();
  const emailValid = emailTyped ? EMAIL.test(emailTyped) : !page.collects_email;
  const payable = page.methods.length > 0;
  const valid =
    variant?.price &&
    variant.available &&
    payable &&
    name.trim() &&
    phone.valid &&
    emailValid &&
    address.trim().length >= 3 &&
    city.trim() &&
    (!needsHandle || handle.trim());

  const submit = () =>
    place.mutate(
      {
        key,
        variant_id: variantId,
        quantity,
        name: name.trim(),
        phone: phone.e164,
        email: emailTyped || null,
        language: locale().startsWith("en") ? "en" : "fr",
        channel,
        social_handle: handle.trim() || null,
        whatsapp_consent: news,
        delivery_option: chosen,
        pay_on_delivery: page.pay_on_delivery && payMode === "delivery",
        delivery: {
          line: address.trim(),
          city: city.trim(),
          country: page.shop.country ?? null,
          landmark: landmark.trim() || null,
        },
        // a mangled link must not block the order: only a real campaign id is sent
        campaign_id: search.c && UUID.test(search.c) ? search.c : null,
      },
      {
        onSuccess: (order) =>
          void navigate({ to: "/o/$token", params: { token: order.token } }),
      },
    );

  return (
    <div className="grid gap-6 md:grid-cols-2">
      <div className="flex flex-col gap-3">
        <Gallery images={page.images} alt={page.name} />
        {page.video && (
          <video
            src={page.video}
            controls
            playsInline
            preload="metadata"
            aria-label={t("video.alt", { name: page.name })}
            className="aspect-video w-full rounded-2xl bg-black"
          />
        )}
      </div>
      <div className="flex flex-col gap-5">
        <div>
          <p className="flex items-center gap-2 text-sm text-muted">
            {page.shop.logo && (
              <img
                src={page.shop.logo}
                alt=""
                className="size-6 rounded-md border border-line bg-white object-contain"
              />
            )}
            {page.shop.name}
          </p>
          <h1 className="font-display text-2xl font-semibold">{page.name}</h1>
          {page.brand && <p className="text-sm text-muted">{page.brand}</p>}
          <p className="mt-2 text-2xl font-semibold tabular-nums">
            {variant?.price ? (
              <SalePrice price={variant.price} compareAt={variant.compare_at} />
            ) : (
              t("storefront.noPrice")
            )}
          </p>
          <div className="mt-1">
            <SaleBadge sale={page.sale} />
          </div>
          <div className="mt-2">
            {variant?.available ? (
              <Badge tone="brand">{t("storefront.inStock")}</Badge>
            ) : (
              <Badge tone="danger">{t("storefront.soldOut")}</Badge>
            )}
          </div>
        </div>
        {page.description && (
          <p className="whitespace-pre-line text-sm text-ink/80">
            {page.description}
          </p>
        )}

        <Card className="flex flex-col gap-4">
          {page.variants.length > 1 && (
            <Field label={t("storefront.variant")}>
              {(p) => (
                <Select
                  {...p}
                  value={variantId}
                  onChange={(e) => setVariantId(e.target.value)}
                >
                  {page.variants.map((v) => (
                    <option key={v.variant_id} value={v.variant_id}>
                      {v.label}
                      {v.available ? "" : ` (${t("storefront.soldOut")})`}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          <div className="flex items-center justify-between gap-3">
            <span className="text-sm font-medium" id="qty-label">
              {t("storefront.quantity")}
            </span>
            <div
              className="flex items-center gap-2"
              role="group"
              aria-labelledby="qty-label"
            >
              <Button
                size="sm"
                variant="secondary"
                aria-label={t("storefront.less")}
                disabled={quantity <= 1}
                onClick={() => setQuantity((q) => q - 1)}
              >
                <Minus className="size-4" aria-hidden />
              </Button>
              <span className="w-8 text-center font-semibold tabular-nums">
                {quantity}
              </span>
              <Button
                size="sm"
                variant="secondary"
                aria-label={t("storefront.more")}
                disabled={quantity >= page.max_quantity}
                onClick={() => setQuantity((q) => q + 1)}
              >
                <Plus className="size-4" aria-hidden />
              </Button>
            </div>
          </div>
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
            hint={page.collects_email ? t("storefront.emailHint") : undefined}
            optional={!page.collects_email}
            error={
              emailTyped && !EMAIL.test(emailTyped)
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
          {page.express_fee && (
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-1 text-sm font-medium">
                {t("delivery.mode")}
              </legend>
              {(["standard", "express"] as const).map((o) => {
                const price =
                  o === "express"
                    ? formatMoney(page.express_fee, locale())
                    : page.delivery_fee
                      ? formatMoney(page.delivery_fee, locale())
                      : t("delivery.free");
                return (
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
                    <span className="tabular-nums text-muted">{price}</span>
                  </label>
                );
              })}
            </fieldset>
          )}
          {page.pay_on_delivery && (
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
          <Field label={t("storefront.channel")}>
            {(p) => (
              <Select
                {...p}
                value={channel}
                onChange={(e) => setChannel(e.target.value as SalesChannel)}
              >
                {ONLINE_CHANNELS.map((c) => (
                  <option key={c} value={c}>
                    {t(`salesChannels.${c}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {["facebook", "instagram", "tiktok", "whatsapp"].includes(
            channel,
          ) && (
            <Field
              label={t("storefront.account", {
                network: t(`salesChannels.${channel}`),
              })}
              hint={
                channel === "whatsapp"
                  ? t("storefront.whatsappHint")
                  : t("storefront.accountHint")
              }
              optional={!needsHandle}
            >
              {(p) => (
                <Input
                  {...p}
                  maxLength={200}
                  placeholder={channel === "whatsapp" ? "" : "@"}
                  value={handle}
                  onChange={(e) => setHandle(e.target.value)}
                />
              )}
            </Field>
          )}
          <label className="flex items-start gap-2 text-sm text-muted">
            <input
              type="checkbox"
              className="mt-1 size-4"
              checked={news}
              onChange={(e) => setNews(e.target.checked)}
            />
            <span>{t("storefront.news", { shop: page.shop.name })}</span>
          </label>
          <ErrorBanner error={place.error} />
          {!payable && (
            <p className="rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
              {t("storefront.noOnlinePayment")}
            </p>
          )}
          <div className="flex flex-col gap-1 border-t border-line pt-4">
            {(page.delivery_fee || page.express_fee) && (
              <>
                <div className="flex justify-between text-sm text-muted">
                  <span>{t("common.subtotal")}</span>
                  <span className="tabular-nums">
                    {formatMoney(total, locale())}
                  </span>
                </div>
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
              </>
            )}
            <div className="flex items-center justify-between">
              <span className="text-sm text-muted">{t("common.total")}</span>
              <span className="text-xl font-semibold tabular-nums">
                {formatMoney(grandTotal, locale())}
              </span>
            </div>
          </div>
          <Button
            className="w-full"
            loading={place.isPending}
            disabled={!valid}
            onClick={submit}
          >
            <ShoppingBag className="size-5" aria-hidden />
            {t("storefront.order")}
          </Button>
          <p className="text-xs text-muted">
            {t("storefront.methods", {
              methods: page.methods
                .map((m: SalePaymentMethod) => t(`storefront.methodNames.${m}`))
                .join(", "),
            })}
          </p>
          <p className="text-xs text-muted">{t("storefront.privacy")}</p>
        </Card>
      </div>
    </div>
  );
}

function Gallery({ images, alt }: { images: string[]; alt: string }) {
  const { t } = useTranslation();
  const [n, setN] = useState(0);
  if (!images.length)
    return (
      <div className="flex aspect-square items-center justify-center rounded-2xl bg-canvas text-muted">
        <ImageOff className="size-10" aria-hidden />
      </div>
    );
  return (
    <div className="flex flex-col gap-3">
      <img
        src={images[n]}
        alt={alt}
        className="aspect-square w-full rounded-2xl bg-canvas object-cover"
      />
      {images.length > 1 && (
        <div className="flex gap-2">
          {images.map((url, i) => (
            <button
              key={url}
              type="button"
              aria-label={t("photos.alt", { name: alt, n: i + 1 })}
              aria-current={i === n}
              onClick={() => setN(i)}
              className={cn(
                "size-16 overflow-hidden rounded-lg ring-2",
                i === n ? "ring-brand" : "ring-transparent",
              )}
            >
              <img src={url} alt="" className="size-full object-cover" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

import {
  amountToInput,
  formatMoney,
  newUuid,
  parseAmount,
  type Sale,
  type SalePaymentMethod,
  type SalesChannel,
} from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import {
  CheckCircle2,
  Copy,
  Link2,
  MessageCircle,
  Receipt,
  Trash2,
  UserCheck,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { config } from "@/config";
import { type PickedVariant, ProductPicker } from "@/components/product-picker";
import {
  Button,
  Dialog,
  ErrorBanner,
  Field,
  Input,
  Select,
} from "@/components/ui";
import { PhoneField, usePhone } from "@/components/phone-field";
import { locale } from "@/i18n";
import { EMAIL, EUROPE } from "@/lib/phone";
import { useShopProfile } from "@/lib/queries";
import { useDebounced } from "@/lib/use-debounced";
import {
  useCustomers,
  useOrder,
  useRecordSale,
  useStartCheckout,
} from "@/lib/sales-queries";
import { useShop } from "@/shop";

const CHANNELS: SalesChannel[] = [
  "store",
  "whatsapp",
  "facebook",
  "instagram",
  "tiktok",
  "other",
];
const SOCIAL: SalesChannel[] = ["facebook", "instagram", "tiktok", "whatsapp"];
const METHODS: SalePaymentMethod[] = ["cash", "mobile_money"];
/** Not a received-by-the-shop method: the customer pays online from a link or QR code. */
const ONLINE = "online";
/** Côte d'Ivoire: the customer pays the courier by SPI on delivery (a courier link is made). */
const ON_DELIVERY = "delivery";
type Method = SalePaymentMethod | typeof ONLINE | typeof ON_DELIVERY;

interface Line {
  variantId: string;
  label: string;
  quantity: string;
  price: string; // major units, editable (negotiated price)
}

/** wa.me wants the number without + or spaces. */
export const waNumber = (e164: string) => e164.replace(/\D/g, "");

/**
 * A sale in the shop (or an order taken by phone / WhatsApp and paid to the shop): stock goes down, the
 * customer book learns the buyer, and a numbered receipt is ready to share.
 */
export function NewSaleDialog({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const shop = useShop().current;
  const currency = shop?.currency ?? "XOF";
  const record = useRecordSale();
  const checkout = useStartCheckout();
  const profile = useShopProfile();
  const [pay, setPay] = useState<{
    id: string;
    token: string;
    courier: string | null;
  } | null>(null);
  const [key, setKey] = useState(newUuid);
  const [lines, setLines] = useState<Line[]>([]);
  const phone = usePhone(profile.data?.country);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [channel, setChannel] = useState<SalesChannel>("store");
  const [handle, setHandle] = useState("");
  const [method, setMethod] = useState<Method>("cash");
  const [note, setNote] = useState("");
  const [address, setAddress] = useState("");
  const [city, setCity] = useState("");
  const courierPhone = usePhone(profile.data?.country);
  const [courierFee, setCourierFee] = useState("");
  const [done, setDone] = useState<Sale | null>(null);

  const digits = useDebounced(phone.e164.replace(/\D/g, ""), 300);
  const known = useCustomers(digits.length >= 6 ? digits : "__none__");
  const match = digits.length >= 6 ? known.data?.items[0] : undefined;

  const add = ({ variant, label }: PickedVariant) => {
    const price = variant.prices.find((p) => p.currency === currency);
    setLines((ls) => [
      ...ls,
      {
        variantId: variant.id,
        label,
        quantity: "1",
        price: amountToInput(price?.amount ?? null, currency),
      },
    ]);
  };
  const parsed = lines.map((l) => ({
    ...l,
    qty: Number(l.quantity),
    amount: parseAmount(l.price, currency),
  }));
  const total = parsed.reduce(
    (sum, l) => sum + (l.amount ?? 0) * (Number.isInteger(l.qty) ? l.qty : 0),
    0,
  );
  const knownHandle = match?.socials[channel as "facebook"] ?? null;
  const needsHandle =
    ["facebook", "instagram", "tiktok"].includes(channel) && !knownHandle;
  const emailTyped = email.trim();
  const needsEmail = EUROPE.has((profile.data?.country ?? "").toUpperCase());
  const emailValid = emailTyped
    ? EMAIL.test(emailTyped)
    : !(method === ONLINE && needsEmail);

  const valid =
    parsed.length > 0 &&
    parsed.every(
      (l) =>
        Number.isInteger(l.qty) &&
        l.qty >= 1 &&
        l.qty <= 999 &&
        l.amount !== null &&
        l.amount >= 0,
    ) &&
    phone.valid &&
    emailValid &&
    (name.trim() || match) &&
    (!needsHandle || handle.trim()) &&
    (!address.trim() || city.trim()) &&
    (method !== ON_DELIVERY ||
      (address.trim().length >= 3 &&
        city.trim() &&
        courierPhone.valid &&
        parseAmount(courierFee, currency) !== null));

  const submit = () => {
    const common = {
      key,
      lines: parsed.map((l) => ({
        variant_id: l.variantId,
        quantity: l.qty,
        unit_price: { amount: l.amount!, currency },
      })),
      phone: phone.e164,
      name: name.trim() || match?.name || "",
      channel,
      social_handle: handle.trim() || knownHandle,
      note: note.trim() || null,
    };
    if (method === ONLINE || method === ON_DELIVERY)
      checkout.mutate(
        {
          ...common,
          delivery: address.trim()
            ? { line: address.trim(), city: city.trim() }
            : null,
          pay_on_delivery: method === ON_DELIVERY,
          email: emailTyped || null,
          language: locale().startsWith("en") ? "en" : "fr",
          courier_phone: method === ON_DELIVERY ? courierPhone.e164 : null,
          courier_fee:
            method === ON_DELIVERY
              ? { amount: parseAmount(courierFee, currency) ?? 0, currency }
              : null,
        },
        {
          onSuccess: (o) =>
            setPay({
              id: o.id,
              token: o.token,
              courier: o.courier_token ?? null,
            }),
        },
      );
    else record.mutate({ ...common, method }, { onSuccess: setDone });
  };

  const again = () => {
    setDone(null);
    setPay(null);
    checkout.reset();
    setLines([]);
    phone.reset();
    courierPhone.reset();
    setEmail("");
    setName("");
    setHandle("");
    setNote("");
    setAddress("");
    setCity("");
    setChannel("store");
    setKey(newUuid());
    record.reset();
  };

  if (pay)
    return (
      <PayByLink
        orderId={pay.id}
        token={pay.token}
        courier={pay.courier}
        phone={phone.e164}
        onClose={onClose}
        again={again}
      />
    );

  if (done) {
    const receiptUrl = `${window.location.origin}/r/${done.receipt_token}`;
    const text = t("receipt.shareText", {
      shop: shop?.name ?? "",
      number: done.receipt_number,
      total: formatMoney(done.total, locale()),
      url: receiptUrl,
    });
    return (
      <Dialog
        open
        onClose={onClose}
        title={t("newSale.done", { number: done.receipt_number })}
        footer={
          <>
            <Button variant="secondary" onClick={onClose}>
              {t("common.close")}
            </Button>
            <Button onClick={again}>{t("newSale.another")}</Button>
          </>
        }
      >
        <p className="text-sm">
          {t("newSale.doneBody", {
            total: formatMoney(done.total, locale()),
            name: done.buyer.name,
          })}
        </p>
        <div className="mt-4 flex flex-wrap gap-2">
          <Link
            to="/r/$token"
            params={{ token: done.receipt_token }}
            target="_blank"
          >
            <Button variant="secondary">
              <Receipt className="size-4" aria-hidden />
              {t("orderPage.receipt")}
            </Button>
          </Link>
          <a
            href={`https://wa.me/${waNumber(done.buyer.phone)}?text=${encodeURIComponent(text)}`}
            target="_blank"
            rel="noreferrer"
          >
            <Button variant="secondary">
              <MessageCircle className="size-4" aria-hidden />
              {t("newSale.sendWhatsApp")}
            </Button>
          </a>
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={t("newSale.title")}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button
            loading={record.isPending || checkout.isPending}
            disabled={!valid}
            onClick={submit}
          >
            {t(
              method === ONLINE || method === ON_DELIVERY
                ? "newSale.submitOnline"
                : "newSale.submit",
              {
                total: formatMoney({ amount: total, currency }, locale()),
              },
            )}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <ProductPicker
          onPick={add}
          exclude={new Set(lines.map((l) => l.variantId))}
        />
        {lines.length > 0 && (
          <ul className="flex flex-col gap-2">
            {lines.map((l, i) => (
              <li
                key={l.variantId}
                className="grid grid-cols-[1fr_4.5rem_7rem_auto] items-center gap-2 text-sm"
              >
                <span className="truncate">{l.label}</span>
                <Input
                  type="number"
                  min={1}
                  max={999}
                  aria-label={t("newSale.quantityFor", { label: l.label })}
                  value={l.quantity}
                  onChange={(e) =>
                    setLines((ls) =>
                      ls.map((x, j) =>
                        j === i ? { ...x, quantity: e.target.value } : x,
                      ),
                    )
                  }
                />
                <Input
                  inputMode="decimal"
                  aria-label={t("newSale.priceFor", { label: l.label })}
                  value={l.price}
                  onChange={(e) =>
                    setLines((ls) =>
                      ls.map((x, j) =>
                        j === i ? { ...x, price: e.target.value } : x,
                      ),
                    )
                  }
                />
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={t("newSale.remove", { label: l.label })}
                  onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          <PhoneField
            phone={phone}
            label={t("storefront.phone")}
            hint={match ? t("newSale.known", { name: match.name }) : undefined}
          />
          <Field label={t("storefront.name")} optional={!!match}>
            {(p) => (
              <Input
                {...p}
                maxLength={120}
                placeholder={match?.name}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </Field>
          <Field label={t("newSale.channel")}>
            {(p) => (
              <Select
                {...p}
                value={channel}
                onChange={(e) => setChannel(e.target.value as SalesChannel)}
              >
                {CHANNELS.map((c) => (
                  <option key={c} value={c}>
                    {t(`salesChannels.${c}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label={t("newSale.method")}>
            {(p) => (
              <Select
                {...p}
                value={method}
                onChange={(e) => setMethod(e.target.value as Method)}
              >
                {METHODS.map((m) => (
                  <option key={m} value={m}>
                    {t(`salePaymentMethods.${m}`)}
                  </option>
                ))}
                <option value={ONLINE}>{t("newSale.online")}</option>
                {profile.data?.country === "CI" && (
                  <option value={ON_DELIVERY}>{t("newSale.onDelivery")}</option>
                )}
              </Select>
            )}
          </Field>
          {SOCIAL.includes(channel) && (
            <Field
              label={t("storefront.account", {
                network: t(`salesChannels.${channel}`),
              })}
              optional={!needsHandle}
              hint={
                channel === "whatsapp"
                  ? t("storefront.whatsappHint")
                  : knownHandle
                    ? t("newSale.knownAccount", { handle: knownHandle })
                    : undefined
              }
              className="sm:col-span-2"
            >
              {(p) => (
                <Input
                  {...p}
                  maxLength={200}
                  placeholder={knownHandle ?? "@"}
                  value={handle}
                  onChange={(e) => setHandle(e.target.value)}
                />
              )}
            </Field>
          )}
          {(method === ONLINE || method === ON_DELIVERY) && (
            <>
              <Field
                label={t(
                  method === ON_DELIVERY
                    ? "delivery.address"
                    : "delivery.optional",
                )}
                optional={method !== ON_DELIVERY}
                className="sm:col-span-2"
              >
                {(p) => (
                  <Input
                    {...p}
                    maxLength={200}
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                  />
                )}
              </Field>
              {(address.trim() || method === ON_DELIVERY) && (
                <Field label={t("delivery.city")} className="sm:col-span-2">
                  {(p) => (
                    <Input
                      {...p}
                      maxLength={120}
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                    />
                  )}
                </Field>
              )}
              <Field
                label={t("storefront.email")}
                hint={needsEmail ? t("storefront.emailHint") : undefined}
                optional={!needsEmail}
                error={
                  emailTyped && !EMAIL.test(emailTyped)
                    ? t("storefront.emailInvalid")
                    : undefined
                }
                className="sm:col-span-2"
              >
                {(p) => (
                  <Input
                    {...p}
                    type="email"
                    inputMode="email"
                    maxLength={200}
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                )}
              </Field>
              {method === ON_DELIVERY && (
                <>
                  <PhoneField
                    phone={courierPhone}
                    label={t("courier.phone")}
                    hint={t("courier.phoneHint")}
                  />
                  <Field label={t("courier.fee")} hint={t("courier.feeHint")}>
                    {(p) => (
                      <Input
                        {...p}
                        inputMode="decimal"
                        value={courierFee}
                        onChange={(e) => setCourierFee(e.target.value)}
                      />
                    )}
                  </Field>
                </>
              )}
            </>
          )}
          <Field label={t("stock.note")} optional className="sm:col-span-2">
            {(p) => (
              <Input
                {...p}
                maxLength={500}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            )}
          </Field>
        </div>
        {match && (
          <p className="flex items-center gap-2 text-sm text-brand-dark">
            <UserCheck className="size-4" aria-hidden />
            {t("newSale.inBook", { count: match.orders_count })}
          </p>
        )}
        <ErrorBanner error={record.error ?? checkout.error} />
      </div>
    </Dialog>
  );
}

/**
 * The customer pays from a link or QR code (wallet, card, Apple Pay): the units are held meanwhile. The
 * screen follows the order: paid -> the sale and its receipt; failed or expired -> the units are released.
 */
function PayByLink({
  orderId,
  token,
  courier,
  phone,
  onClose,
  again,
}: {
  orderId: string;
  token: string;
  courier: string | null;
  phone: string;
  onClose: () => void;
  again: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const shop = useShop().current;
  const order = useOrder(orderId);
  const o = order.data;
  const api = (config.apiBaseUrl || window.location.origin).replace(/\/$/, "");
  const link = `${window.location.origin}/${courier ? `d/${courier}` : `o/${token}`}`;
  const status = o?.status ?? "placed";
  const waiting = status === "placed" || status === "awaiting_payment";
  const text = t(courier ? "newSale.courierText" : "newSale.linkText", {
    number: o?.number ?? "",
    shop: shop?.name ?? "",
    total: o ? formatMoney(o.total, locale()) : "",
    url: link,
  });
  return (
    <Dialog
      open
      onClose={onClose}
      title={t("newSale.payTitle", { number: o?.number ?? "" })}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.close")}
          </Button>
          {!waiting && <Button onClick={again}>{t("newSale.another")}</Button>}
        </>
      }
    >
      {waiting ? (
        <div className="flex flex-col items-center gap-3 text-center">
          <p className="text-sm">
            {t(courier ? "newSale.courierWaiting" : "newSale.payWaiting", {
              total: o ? formatMoney(o.total, locale()) : "",
            })}
          </p>
          {!courier && (
            <img
              src={`${api}/api/v1/public/orders/${token}/qr.svg`}
              alt={t("newSale.qrAlt")}
              className="size-52 rounded-lg border border-line bg-white p-2"
            />
          )}
          <p className="text-xs text-muted">
            {t(courier ? "newSale.courierHint" : "newSale.payMethods")}
          </p>
          <div className="flex flex-wrap justify-center gap-2">
            <Button
              size="sm"
              variant="secondary"
              onClick={() =>
                void navigator.clipboard
                  .writeText(link)
                  .then(() => toast(t("newSale.linkCopied")))
              }
            >
              <Copy className="size-4" aria-hidden />
              {t("newSale.copyLink")}
            </Button>
            <a
              href={`https://wa.me/${courier ? "" : waNumber(phone)}?text=${encodeURIComponent(text)}`}
              target="_blank"
              rel="noreferrer"
            >
              <Button size="sm" variant="secondary">
                <MessageCircle className="size-4" aria-hidden />
                {t(
                  courier
                    ? "newSale.sendCourierWhatsApp"
                    : "newSale.sendLinkWhatsApp",
                )}
              </Button>
            </a>
            <a href={link} target="_blank" rel="noreferrer">
              <Button size="sm" variant="ghost">
                <Link2 className="size-4" aria-hidden />
                {t("newSale.openLink")}
              </Button>
            </a>
          </div>
          <p className="text-xs text-muted">{t("newSale.holdNote")}</p>
        </div>
      ) : status === "paid" ? (
        <p className="flex items-center gap-2 text-sm text-brand-dark">
          <CheckCircle2 className="size-5" aria-hidden />
          {t("newSale.payPaid")}
        </p>
      ) : (
        <p className="flex items-center gap-2 text-sm text-danger">
          <XCircle className="size-5" aria-hidden />
          {t(
            `newSale.payClosed.${status === "expired" ? "expired" : status === "out_of_stock" ? "out_of_stock" : "cancelled"}`,
          )}
        </p>
      )}
    </Dialog>
  );
}

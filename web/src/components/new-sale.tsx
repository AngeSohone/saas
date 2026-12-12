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
import { MessageCircle, Receipt, Trash2, UserCheck } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type PickedVariant, ProductPicker } from "@/components/product-picker";
import {
  Button,
  Dialog,
  ErrorBanner,
  Field,
  Input,
  Select,
} from "@/components/ui";
import { locale } from "@/i18n";
import { useDebounced } from "@/lib/use-debounced";
import { useCustomers, useRecordSale } from "@/lib/sales-queries";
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
  const [key, setKey] = useState(newUuid);
  const [lines, setLines] = useState<Line[]>([]);
  const [phone, setPhone] = useState("");
  const [name, setName] = useState("");
  const [channel, setChannel] = useState<SalesChannel>("store");
  const [handle, setHandle] = useState("");
  const [method, setMethod] = useState<SalePaymentMethod>("cash");
  const [note, setNote] = useState("");
  const [done, setDone] = useState<Sale | null>(null);

  const digits = useDebounced(phone.replace(/\D/g, ""), 300);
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
    phone.trim().length >= 6 &&
    (name.trim() || match) &&
    (!needsHandle || handle.trim());

  const submit = () =>
    record.mutate(
      {
        key,
        lines: parsed.map((l) => ({
          variant_id: l.variantId,
          quantity: l.qty,
          unit_price: { amount: l.amount!, currency },
        })),
        phone: phone.trim(),
        name: name.trim() || match?.name || "",
        method,
        channel,
        social_handle: handle.trim() || knownHandle,
        note: note.trim() || null,
      },
      { onSuccess: setDone },
    );

  const again = () => {
    setDone(null);
    setLines([]);
    setPhone("");
    setName("");
    setHandle("");
    setNote("");
    setChannel("store");
    setKey(newUuid());
    record.reset();
  };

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
          <Button loading={record.isPending} disabled={!valid} onClick={submit}>
            {t("newSale.submit", {
              total: formatMoney({ amount: total, currency }, locale()),
            })}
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
          <Field
            label={t("storefront.phone")}
            hint={match ? t("newSale.known", { name: match.name }) : undefined}
          >
            {(p) => (
              <Input
                {...p}
                type="tel"
                inputMode="tel"
                maxLength={30}
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
            )}
          </Field>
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
                onChange={(e) => setMethod(e.target.value as SalePaymentMethod)}
              >
                {METHODS.map((m) => (
                  <option key={m} value={m}>
                    {t(`salePaymentMethods.${m}`)}
                  </option>
                ))}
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
        <ErrorBanner error={record.error} />
      </div>
    </Dialog>
  );
}

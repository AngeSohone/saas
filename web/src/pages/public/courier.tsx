import { formatMoney } from "@gnango/api-client";
import {
  BellRing,
  CheckCircle2,
  MapPin,
  MessageCircle,
  Banknote,
  PackageCheck,
  Phone,
  XCircle,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, Card, ErrorBanner, PageLoader } from "@/components/ui";
import { config } from "@/config";
import { locale } from "@/i18n";
import { useConfirmDelivery, useCourierDelivery } from "@/lib/sales-queries";

import { PublicNotFound } from "./layout";

const digits = (phone: string) => phone.replace(/\D/g, "");

/** A short double beep: the courier may not be looking at the screen when the payment arrives. */
function beep(ctx: AudioContext | null) {
  if (!ctx) return;
  [0, 0.25].forEach((delay) => {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = 880;
    gain.gain.value = 0.2;
    osc.connect(gain).connect(ctx.destination);
    osc.start(ctx.currentTime + delay);
    osc.stop(ctx.currentTime + delay + 0.18);
  });
}

/**
 * `/d/{token}`: the courier's page, with no account (the link is the key). Who to call, where to go, how much
 * to collect and a QR code the customer scans to pay by SPI. When the payment is confirmed the page says so
 * out loud (sound, vibration, notification if allowed), and the stock has already been updated.
 */
export function CourierPage({ token }: { token: string }) {
  const { t } = useTranslation();
  const query = useCourierDelivery(token);
  const deliver = useConfirmDelivery(token);
  const d = query.data;
  const audio = useRef<AudioContext | null>(null);
  const [alerts, setAlerts] = useState(
    typeof Notification !== "undefined" &&
      Notification.permission === "granted",
  );
  const last = useRef<string | undefined>(undefined);

  // paid while this page was open: tell the courier (not when the page opens on an already paid order)
  useEffect(() => {
    if (!d) return;
    if (d.status === "paid" && last.current && last.current !== "paid") {
      beep(audio.current);
      navigator.vibrate?.([300, 120, 300, 120, 600]);
      if (
        typeof Notification !== "undefined" &&
        Notification.permission === "granted"
      )
        new Notification(t("courier.paidTitle"), {
          body: t("courier.paidNotification", {
            number: d.number,
            total: formatMoney(d.total, locale()),
          }),
        });
    }
    last.current = d.status;
    document.title =
      d.status === "paid"
        ? `✓ ${t("courier.paidTitle")} · ${d.number}`
        : `${d.number} · ${d.shop_name}`;
  }, [d, t]);

  if (query.isLoading) return <PageLoader />;
  if (!d) return <PublicNotFound />;

  const api = (config.apiBaseUrl || window.location.origin).replace(/\/$/, "");
  const waiting = d.status === "placed" || d.status === "awaiting_payment";
  const closed = !waiting && d.status !== "paid";
  const where = d.delivery
    ? [d.delivery.line, d.delivery.city, d.delivery.landmark]
        .filter(Boolean)
        .join(", ")
    : "";

  const enableAlerts = async () => {
    // a browser starts sound and notifications only after a tap
    audio.current ??= new AudioContext();
    await audio.current.resume();
    if (typeof Notification !== "undefined")
      setAlerts((await Notification.requestPermission()) === "granted");
    beep(audio.current);
  };

  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-4">
      <header>
        <p className="text-sm text-muted">{d.shop_name}</p>
        <h1 className="font-display text-xl font-semibold">
          {t("courier.title", { number: d.number })}
        </h1>
      </header>

      {d.status === "paid" && (
        <div role="status">
          <Card className="border-brand bg-brand-soft">
            <p className="flex items-center gap-2 text-lg font-semibold text-brand-dark">
              <CheckCircle2 className="size-6" aria-hidden />
              {d.delivered_at
                ? t("courier.deliveredTitle")
                : t("courier.paidTitle")}
            </p>
            <p className="mt-1 text-sm">
              {d.delivered_at
                ? t("courier.deliveredBody", {
                    method: t(`salePaymentMethods.${d.payment_method ?? "spi"}`),
                  })
                : t("courier.paidBody")}
            </p>
          </Card>
        </div>
      )}
      {closed && (
        <div role="status">
          <Card className="border-danger bg-danger-soft">
            <p className="flex items-center gap-2 text-lg font-semibold text-danger">
              <XCircle className="size-6" aria-hidden />
              {t("courier.closedTitle")}
            </p>
            <p className="mt-1 text-sm">{t("courier.closedBody")}</p>
          </Card>
        </div>
      )}

      <Card>
        <p className="text-sm text-muted">
          {t(waiting ? "courier.toCollect" : "courier.total")}
        </p>
        <p className="text-3xl font-semibold tabular-nums">
          {formatMoney(d.total, locale())}
        </p>
        {d.delivery_fee && (
          <p className="text-sm text-muted">
            {t("courier.feeIncluded", {
              fee: formatMoney(d.delivery_fee, locale()),
            })}
          </p>
        )}
      </Card>

      <Card>
        <p className="text-sm text-muted">{t("courier.customer")}</p>
        <p className="text-lg font-medium">{d.customer_name}</p>
        <p className="tabular-nums">{d.customer_phone}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <a href={`tel:${d.customer_phone}`}>
            <Button>
              <Phone className="size-4" aria-hidden />
              {t("courier.call")}
            </Button>
          </a>
          <a
            href={`https://wa.me/${digits(d.customer_phone)}`}
            target="_blank"
            rel="noreferrer"
          >
            <Button variant="secondary">
              <MessageCircle className="size-4" aria-hidden />
              WhatsApp
            </Button>
          </a>
        </div>
      </Card>

      {d.delivery && (
        <Card>
          <p className="text-sm text-muted">{t("courier.address")}</p>
          <p className="font-medium">{d.delivery.line}</p>
          <p>
            {d.delivery.city}
            {d.delivery.country ? `, ${d.delivery.country}` : ""}
          </p>
          {d.delivery.landmark && (
            <p className="text-muted">
              {t("delivery.landmark")} : {d.delivery.landmark}
            </p>
          )}
          <a
            className="mt-3 inline-block"
            href={`https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(where)}`}
            target="_blank"
            rel="noreferrer"
          >
            <Button variant="secondary">
              <MapPin className="size-4" aria-hidden />
              {t("courier.map")}
            </Button>
          </a>
        </Card>
      )}

      <Card>
        <p className="mb-2 text-sm text-muted">{t("courier.items")}</p>
        <ul className="flex flex-col gap-1 text-sm">
          {d.lines.map((l) => (
            <li key={l.variant_id} className="flex justify-between gap-3">
              <span>
                {l.label} <span className="text-muted">× {l.quantity}</span>
              </span>
              <span className="tabular-nums">
                {formatMoney(l.total, locale())}
              </span>
            </li>
          ))}
        </ul>
        {d.note && <p className="mt-2 text-sm text-muted">{d.note}</p>}
      </Card>

      {d.can_pay && (
        <Card className="items-center text-center">
          <p className="font-medium">{t("courier.scanTitle")}</p>
          <img
            src={`${api}/api/v1/public/deliveries/${token}/qr.svg`}
            alt={t("courier.qrAlt")}
            className="mx-auto my-3 size-52 rounded-lg border border-line bg-white p-2"
          />
          <p className="text-sm text-muted">{t("courier.scanHint")}</p>
        </Card>
      )}

      {waiting && (
        <Card className="flex flex-col gap-2">
          <p className="font-medium">{t("courier.cashTitle")}</p>
          <p className="text-sm text-muted">
            {t("courier.cashHint", { total: formatMoney(d.total, locale()) })}
          </p>
          <Button
            className="w-full justify-center gap-2"
            loading={deliver.isPending}
            onClick={() => deliver.mutate(true)}
          >
            <Banknote className="size-4" aria-hidden />
            {t("courier.cashDone")}
          </Button>
          <ErrorBanner error={deliver.error} />
        </Card>
      )}
      {d.status === "paid" && !d.delivered_at && (
        <Button
          className="w-full justify-center gap-2"
          loading={deliver.isPending}
          onClick={() => deliver.mutate(false)}
        >
          <PackageCheck className="size-4" aria-hidden />
          {t("courier.markDelivered")}
        </Button>
      )}
      {waiting && (
        <Button
          variant={alerts ? "ghost" : "secondary"}
          onClick={() => void enableAlerts()}
        >
          <BellRing className="size-4" aria-hidden />
          {t(alerts ? "courier.alertsOn" : "courier.alertsEnable")}
        </Button>
      )}
    </div>
  );
}

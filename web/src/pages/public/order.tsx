import {
  formatMoney,
  type PublicOrder,
  type SalePaymentMethod,
} from "@gnango/api-client";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  CheckCircle2,
  Clock,
  CreditCard,
  FlaskConical,
  Landmark,
  PackageX,
  QrCode,
  Receipt,
  Smartphone,
  Wallet,
  XCircle,
} from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { LineThumb } from "@/components/line-thumb";
import {
  Button,
  Card,
  ErrorBanner,
  PageLoader,
  Spinner,
} from "@/components/ui";
import { locale } from "@/i18n";
import {
  usePublicOrder,
  useSandboxOutcome,
  useStartPayment,
} from "@/lib/sales-queries";
import { cn } from "@/lib/utils";

import { PublicNotFound } from "./layout";

const METHOD_ICON: Record<SalePaymentMethod, typeof QrCode> = {
  spi: Smartphone,
  card: CreditCard,
  cash: CreditCard,
  mobile_money: CreditCard,
  paypal: Wallet,
  paypal_checkout: Wallet,
  bank_transfer: Landmark,
};

/** `/o/{token}`: the order after "Commander": stock being reserved, then payment, then the receipt. */
export function OrderStatusPage({ token }: { token: string }) {
  const order = usePublicOrder(token);
  if (order.isLoading) return <PageLoader />;
  if (!order.data) return <PublicNotFound />;
  return <OrderStatus order={order.data} />;
}

function OrderStatus({ order }: { order: PublicOrder }) {
  const { t } = useTranslation();
  const productId = order.lines[0]?.product_id;
  // Paid while this page was open: once the customer has seen the confirmation, a page opened by a script
  // closes (a browser refuses to close any other), and any other page goes back to the shop's catalogue.
  // Coming back later to an old paid order leaves the page as it is.
  const navigate = useNavigate();
  const seen = useRef(order.status);
  // the payment page sends the customer back here already paid: remember they saw it unpaid in this tab
  const flag = `gnango.unpaid.${order.token}`;
  const waited = sessionStorage.getItem(flag) === "1";
  const justPaid =
    order.status === "paid" && (seen.current !== "paid" || waited);
  useEffect(() => {
    if (order.status !== "paid") {
      sessionStorage.setItem(flag, "1");
      return;
    }
    if (!justPaid && !window.opener) return;
    const timer = window.setTimeout(() => {
      sessionStorage.removeItem(flag);
      if (window.opener) window.close();
      else
        void navigate({
          to: "/c/$shopId",
          params: { shopId: order.shop.id },
          search: { ch: undefined },
        });
    }, 8000);
    return () => window.clearTimeout(timer);
  }, [order.status, order.shop.id, navigate, flag, justPaid]);
  const back = productId ? (
    <Link
      to="/p/$shopId/$productId"
      params={{ shopId: order.shop.id, productId }}
      className="mt-3 text-sm text-brand-dark hover:underline"
    >
      {t("orderPage.backToProduct")}
    </Link>
  ) : null;

  // Pay on delivery: nothing to pay now. The courier's QR code opens this page with `?pay=1`.
  const waitingForCourier =
    order.pay_on_delivery &&
    new URLSearchParams(window.location.search).get("pay") !== "1";

  return (
    <div className="mx-auto flex max-w-lg flex-col gap-4">
      <div>
        <p className="text-sm text-muted">{order.shop.name}</p>
        <h1 className="font-display text-2xl font-semibold">
          {t("orderPage.title", { number: order.number })}
        </h1>
      </div>
      <Summary order={order} />
      {order.status === "placed" && (
        <State icon={<Spinner />} title={t("orderPage.placed")} />
      )}
      {order.status === "awaiting_payment" && waitingForCourier && (
        <p className="rounded-md bg-brand-soft px-3 py-2 text-sm text-brand-dark">
          {t("orderPage.payOnDelivery")}
        </p>
      )}
      {order.status === "awaiting_payment" && !waitingForCourier && (
        <Pay order={order} />
      )}
      {order.status === "paid" && (
        <State
          tone="brand"
          icon={<CheckCircle2 className="size-6" aria-hidden />}
          title={t("orderPage.paid", { name: order.buyer_name })}
          body={t("orderPage.canClose")}
        >
          {order.tracking_code && (
            <div className="mt-3 rounded-md bg-brand-soft px-3 py-2 text-left text-sm">
              <p className="font-medium">{t("orderPage.shipped")}</p>
              <p>
                {order.carrier} · {order.tracking_code}
              </p>
              {order.tracking_url && (
                <a
                  href={order.tracking_url}
                  target="_blank"
                  rel="noreferrer"
                  className="font-medium underline"
                >
                  {t("orderPage.track")}
                </a>
              )}
            </div>
          )}
          {order.receipt_token && (
            <Link to="/r/$token" params={{ token: order.receipt_token }}>
              <Button className="mt-3">
                <Receipt className="size-4" aria-hidden />
                {t("orderPage.receipt")}
              </Button>
            </Link>
          )}
          <Link
            to="/c/$shopId"
            params={{ shopId: order.shop.id }}
            search={{ ch: undefined }}
          >
            <Button className="mt-2 w-full" variant="secondary">
              {t("orderPage.backToCatalog")}
            </Button>
          </Link>
          {justPaid && (
            <p className="mt-2 text-center text-xs text-muted">
              {t("orderPage.backSoon")}
            </p>
          )}
        </State>
      )}
      {order.status === "out_of_stock" && (
        <State
          tone="danger"
          icon={<PackageX className="size-6" aria-hidden />}
          title={t("orderPage.outOfStock")}
          body={
            order.payment?.status === "confirmed"
              ? t("orderPage.outOfStockPaidBody")
              : t("orderPage.outOfStockBody", {
                  count: Number(order.shortages[0]?.available ?? 0),
                })
          }
        >
          {back}
        </State>
      )}
      {(order.status === "expired" || order.status === "cancelled") && (
        <State
          tone="danger"
          icon={<XCircle className="size-6" aria-hidden />}
          title={t(`orderPage.${order.status}`)}
          body={t("orderPage.closedBody")}
        >
          {back}
        </State>
      )}
    </div>
  );
}

function Summary({ order }: { order: PublicOrder }) {
  const { t } = useTranslation();
  return (
    <Card>
      <ul className="flex flex-col gap-2 text-sm">
        {order.lines.map((l) => (
          <li
            key={l.variant_id}
            className="flex items-center justify-between gap-3"
          >
            <span className="flex min-w-0 items-center gap-3">
              <LineThumb src={l.image} />
              <span>
                {l.label} <span className="text-muted">× {l.quantity}</span>
              </span>
            </span>
            <span className="tabular-nums">
              {formatMoney(l.total, locale())}
            </span>
          </li>
        ))}
      </ul>
      {order.delivery_fee && (
        <div className="mt-2 flex justify-between text-sm text-muted">
          <span>
            {t(
              order.delivery_option === "express"
                ? "delivery.expressFee"
                : "delivery.fee",
            )}
          </span>
          <span className="tabular-nums">
            {formatMoney(order.delivery_fee, locale())}
          </span>
        </div>
      )}
      <div className="mt-3 flex justify-between border-t border-line pt-3 font-semibold">
        <span>{t("common.total")}</span>
        <span className="tabular-nums">
          {formatMoney(order.total, locale())}
        </span>
      </div>
      {order.tax && (
        <div className="mt-1 flex justify-between text-sm text-muted">
          <span>{t("common.excludingVat")}</span>
          <span className="tabular-nums">
            {formatMoney(
              { ...order.total, amount: order.total.amount - order.tax.amount },
              locale(),
            )}
          </span>
        </div>
      )}
      {order.tax && (
        <div className="flex justify-between text-sm text-muted">
          <span>{t("common.vatIncluded")}</span>
          <span className="tabular-nums">
            {formatMoney(order.tax, locale())}
          </span>
        </div>
      )}

      {order.delivery && (
        <p className="mt-3 border-t border-line pt-3 text-sm text-muted">
          <span className="font-medium text-ink">{t("delivery.title")}</span>
          <br />
          {[order.delivery.line, order.delivery.city, order.delivery.landmark]
            .filter(Boolean)
            .join(" · ")}
        </p>
      )}
    </Card>
  );
}

function State({
  icon,
  title,
  body,
  tone = "neutral",
  children,
}: {
  icon: ReactNode;
  title: string;
  body?: string;
  tone?: "neutral" | "brand" | "danger";
  children?: ReactNode;
}) {
  return (
    <Card className="flex flex-col items-center p-6 text-center">
      <div
        className={cn(
          "mb-3 flex size-12 items-center justify-center rounded-2xl",
          tone === "brand" && "bg-brand-soft text-brand-text",
          tone === "danger" && "bg-danger-soft text-danger",
          tone === "neutral" && "bg-canvas text-muted",
        )}
      >
        {icon}
      </div>
      <p className="font-semibold" role="status">
        {title}
      </p>
      {body && <p className="mt-1 text-sm text-muted">{body}</p>}
      {children}
    </Card>
  );
}

/**
 * Minutes:seconds left to pay. Counts down from the server's `seconds_left`, taken when the response
 * arrived: the customer's phone clock is often wrong, so `expires_at` is never compared with it.
 */
export function useCountdown(secondsLeft: number | null | undefined) {
  const [anchor, setAnchor] = useState(() => ({
    left: secondsLeft,
    at: Date.now(),
  }));
  const [now, setNow] = useState(() => Date.now());
  if (anchor.left !== secondsLeft)
    setAnchor({ left: secondsLeft, at: Date.now() });
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  if (secondsLeft == null) return null;
  return formatCountdown(anchor.left ?? 0, now - anchor.at);
}

export function formatCountdown(secondsLeft: number, elapsedMs: number) {
  const left = Math.max(0, Math.floor(secondsLeft - elapsedMs / 1000));
  return `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
}

function Pay({ order }: { order: PublicOrder }) {
  const { t } = useTranslation();
  const start = useStartPayment(order.token);
  const left = useCountdown(order.seconds_left);
  const payment = order.payment;
  // "QR code": the same checkout, shown as a code to scan with the phone that holds the wallet / the card
  const [qr, setQr] = useState(false);
  const go = (method: SalePaymentMethod, asQr = false) =>
    start.mutate(method, {
      onSuccess: (p) => {
        if (asQr) setQr(true);
        else if (p.checkout_url && isExternal(p.checkout_url))
          window.location.assign(p.checkout_url);
      },
    });

  return (
    <Card className="flex flex-col gap-3">
      <p className="flex items-center gap-2 text-sm text-muted" role="timer">
        <Clock className="size-4" aria-hidden />
        {t("orderPage.held", { time: left ?? "" })}
      </p>
      {payment?.status === "failed" && (
        <p className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
          {t("orderPage.failed")}
        </p>
      )}
      {payment?.status === "pending" && payment.checkout_url ? (
        <>
          <p className="text-sm">
            {t(
              order.manual_details
                ? "orderPage.manualPending"
                : "orderPage.pending",
            )}
          </p>
          {order.manual_details && (
            <ManualDetails details={order.manual_details} />
          )}
          {qr ? (
            <PaymentQr
              paymentId={payment.id}
              token={order.token}
              method={payment.method}
            />
          ) : (
            <Button
              variant="secondary"
              className="w-full"
              onClick={() => setQr(true)}
            >
              <QrCode className="size-5" aria-hidden />
              {t("orderPage.payQr")}
            </Button>
          )}
          {isExternal(payment.checkout_url) && (
            <a href={payment.checkout_url}>
              <Button className="w-full">{t("orderPage.resume")}</Button>
            </a>
          )}
        </>
      ) : order.methods.length ? (
        order.methods.map((m) => {
          const Icon = METHOD_ICON[m];
          return (
            <div key={m} className="flex flex-col gap-2">
              <Button
                className="w-full"
                loading={start.isPending && start.variables === m && !qr}
                onClick={() => go(m)}
              >
                <Icon className="size-5" aria-hidden />
                {t(`orderPage.payWith.${m}`, {
                  amount: formatMoney(order.total, locale()),
                })}
              </Button>
              <Button
                variant="secondary"
                className="w-full"
                loading={start.isPending && start.variables === m && qr}
                onClick={() => go(m, true)}
              >
                <QrCode className="size-5" aria-hidden />
                {t("orderPage.payQr")}
              </Button>
              <p className="text-center text-xs text-muted">
                {t(`orderPage.payHint.${m}`)}
              </p>
            </div>
          );
        })
      ) : (
        <p className="text-sm text-warning">
          {t("storefront.noOnlinePayment")}
        </p>
      )}
      <ErrorBanner error={start.error} />
    </Card>
  );
}

/** A payment link that leaves this page (PayPal.me, the card checkout), not the order page itself. */
function isExternal(url: string) {
  try {
    return new URL(url, window.location.href).origin !== window.location.origin;
  } catch {
    return false;
  }
}

/** Where to send the money (PayPal or bank), with the reference to write on the payment. */
function ManualDetails({
  details,
}: {
  details: NonNullable<PublicOrder["manual_details"]>;
}) {
  const { t } = useTranslation();
  const rows: [string, string | null | undefined][] = [
    [t("orderPage.manual.paypal"), details.paypal],
    [t("orderPage.manual.holder"), details.holder],
    [t("orderPage.manual.account"), details.account],
    [t("orderPage.manual.bic"), details.bic],
    [t("orderPage.manual.bank"), details.bank_name],
    [t("orderPage.manual.reference"), details.reference],
  ];
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 rounded-lg border border-line p-3 text-sm">
      {rows
        .filter(([, v]) => v)
        .map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted">{label}</dt>
            <dd className="break-all font-medium">{value}</dd>
          </div>
        ))}
    </dl>
  );
}

/** The checkout as a QR code; the page keeps polling and moves on by itself once the payment is confirmed. */
function PaymentQr({
  paymentId,
  token,
  method,
}: {
  paymentId: string;
  token: string;
  method: SalePaymentMethod;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col items-center gap-2 rounded-lg border border-line bg-white p-4">
      <img
        src={`/api/v1/public/payments/${paymentId}/qr.svg?t=${encodeURIComponent(token)}`}
        alt={t("orderPage.qrAlt")}
        className="size-56"
      />
      <p className="text-center text-sm text-muted">
        {t(`orderPage.qrHint.${method}`)}
      </p>
    </div>
  );
}

/** Dev only: the customer plays SPI / Stripe and answers paid or refused. */
export function SalesSandboxPage({
  paymentId,
  token,
}: {
  paymentId: string;
  token: string;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const outcome = useSandboxOutcome(paymentId, token);
  const answer = (paid: boolean) =>
    outcome.mutate(paid, {
      onSuccess: () => void navigate({ to: "/o/$token", params: { token } }),
    });
  return (
    <Card className="mx-auto max-w-md p-8 text-center">
      <div className="mx-auto mb-4 flex size-12 items-center justify-center rounded-2xl bg-warning-soft text-warning">
        <FlaskConical className="size-6" aria-hidden />
      </div>
      <h1 className="font-display text-xl font-semibold">
        {t("orderPage.sandbox.title")}
      </h1>
      <p className="mt-2 text-sm text-muted">{t("orderPage.sandbox.body")}</p>
      <ErrorBanner error={outcome.error} />
      <div className="mt-6 flex flex-col gap-2">
        <Button
          loading={outcome.isPending && outcome.variables}
          disabled={outcome.isPending}
          onClick={() => answer(true)}
        >
          {t("orderPage.sandbox.pay")}
        </Button>
        <Button
          variant="secondary"
          disabled={outcome.isPending}
          onClick={() => answer(false)}
        >
          {t("orderPage.sandbox.refuse")}
        </Button>
      </div>
    </Card>
  );
}

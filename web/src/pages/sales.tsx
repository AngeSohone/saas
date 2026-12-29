import { LineThumb } from "@/components/line-thumb";
import {
  amountToInput,
  formatMoney,
  type OrderDetail,
  type OrderStatus,
  parseAmount,
  type SalePaymentStatus,
  type SalesChannel,
} from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { ExternalLink, Plus, Receipt } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { NewSaleDialog } from "@/components/new-sale";
import { PhoneField, usePhone } from "@/components/phone-field";
import {
  PAGE_SIZE,
  Pagination,
  serverPagination,
  useCursorPager,
} from "@/components/pagination";
import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  CardTitle,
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
import { locale } from "@/i18n";
import {
  useAssignCourier,
  useCancelOrder,
  useConfirmManualPayment,
  useOrder,
  useOrders,
  usePayments,
  useSales,
  useSettleCourier,
  useShipOrder,
} from "@/lib/sales-queries";
import { useShopProfile } from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";
import { useShop } from "@/shop";

export const CHANNELS: SalesChannel[] = [
  "store",
  "facebook",
  "instagram",
  "whatsapp",
  "tiktok",
  "web",
  "other",
];
const ORDER_STATUSES: OrderStatus[] = [
  "placed",
  "awaiting_payment",
  "paid",
  "out_of_stock",
  "expired",
  "cancelled",
];
export const ORDER_TONE: Record<
  OrderStatus,
  "neutral" | "brand" | "warning" | "danger"
> = {
  placed: "warning",
  awaiting_payment: "warning",
  paid: "brand",
  out_of_stock: "danger",
  expired: "neutral",
  cancelled: "neutral",
};
const PAYMENT_TONE: Record<SalePaymentStatus, "brand" | "warning" | "danger"> =
  {
    pending: "warning",
    confirmed: "brand",
    failed: "danger",
  };

function ChannelFilter({
  value,
  onChange,
}: {
  value: SalesChannel | "";
  onChange: (c: SalesChannel | "") => void;
}) {
  const { t } = useTranslation();
  return (
    <Select
      aria-label={t("newSale.channel")}
      className="w-56"
      value={value}
      onChange={(e) => onChange(e.target.value as SalesChannel | "")}
    >
      <option value="">{t("sales.allChannels")}</option>
      {CHANNELS.map((c) => (
        <option key={c} value={c}>
          {t(`salesChannels.${c}`)}
        </option>
      ))}
    </Select>
  );
}

/** Ventes: every paid order with its receipt; "Nouvelle vente" for sales made in the shop. */
export function SalesPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const [channel, setChannel] = useState<SalesChannel | "">("");
  const [selling, setSelling] = useState(false);
  const pager = useCursorPager(channel);
  const sales = useSales({
    channel: channel || undefined,
    cursor: pager.cursor,
  });

  return (
    <>
      <PageHeader
        title={t("sales.title")}
        subtitle={t("sales.subtitle")}
        actions={
          shop.can("sales.sale.create") && (
            <span data-tour="sales-new">
              <Button onClick={() => setSelling(true)}>
                <Plus className="size-4" aria-hidden />
                {t("newSale.title")}
              </Button>
            </span>
          )
        }
      />
      <div className="mb-4">
        <ChannelFilter value={channel} onChange={setChannel} />
      </div>
      <ErrorBanner error={sales.error} onRetry={() => void sales.refetch()} />
      {sales.isLoading ? (
        <Spinner />
      ) : !sales.data?.items.length && pager.page === 1 ? (
        <EmptyState>{t("sales.empty")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("sales.receipt")}</Th>
              <Th>{t("sales.customer")}</Th>
              <Th className="hidden md:table-cell">{t("newSale.channel")}</Th>
              <Th className="hidden lg:table-cell">{t("newSale.method")}</Th>
              <Th className="text-right">{t("common.total")}</Th>
              <Th className="hidden md:table-cell">{t("sales.date")}</Th>
            </tr>
          </thead>
          <tbody>
            {(sales.data?.items ?? []).map((s) => (
              <tr key={s.id} className="hover:bg-canvas">
                <Td>
                  <Link
                    to="/r/$token"
                    params={{ token: s.receipt_token }}
                    target="_blank"
                    className="inline-flex items-center gap-1 font-medium text-brand-dark hover:underline"
                  >
                    {s.receipt_number}
                    <ExternalLink className="size-3" aria-hidden />
                  </Link>
                  <Link
                    to="/orders/$orderId"
                    params={{ orderId: s.order_id }}
                    className="block text-xs text-muted hover:underline"
                  >
                    {s.order_number}
                  </Link>
                </Td>
                <Td>
                  <Link
                    to="/customers/$customerId"
                    params={{ customerId: s.buyer.customer_id }}
                    className="hover:underline"
                  >
                    {s.buyer.name}
                  </Link>
                  <span className="block text-xs text-muted">
                    {s.buyer.phone}
                  </span>
                </Td>
                <Td className="hidden md:table-cell">
                  {t(`salesChannels.${s.channel}`)}
                  {s.buyer.social_handle && s.channel !== "store" && (
                    <span className="block text-xs text-muted">
                      {s.buyer.social_handle}
                    </span>
                  )}
                </Td>
                <Td className="hidden lg:table-cell">
                  {t(`salePaymentMethods.${s.payment_method}`)}
                </Td>
                <Td className="text-right font-medium tabular-nums">
                  {formatMoney(s.total, locale())}
                </Td>
                <Td className="hidden md:table-cell">
                  {formatDateTime(s.paid_at, locale())}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        {...serverPagination(pager, sales.data, sales.isPlaceholderData)}
      />
      {selling && <NewSaleDialog onClose={() => setSelling(false)} />}
    </>
  );
}

/** Commandes: online orders (payment page) and shop sales, with where they came from and who ordered. */
export function OrdersPage() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<OrderStatus | "">("");
  const [channel, setChannel] = useState<SalesChannel | "">("");
  const pager = useCursorPager([status, channel]);
  const orders = useOrders({
    status: status || undefined,
    channel: channel || undefined,
    cursor: pager.cursor,
    limit: PAGE_SIZE,
  });

  return (
    <>
      <PageHeader title={t("orders.title")} subtitle={t("orders.subtitle")} />
      <div className="mb-4 flex flex-wrap gap-3">
        <Select
          aria-label={t("common.status")}
          className="w-56"
          value={status}
          onChange={(e) => setStatus(e.target.value as OrderStatus | "")}
        >
          <option value="">{t("common.all")}</option>
          {ORDER_STATUSES.map((s) => (
            <option key={s} value={s}>
              {t(`orders.status.${s}`)}
            </option>
          ))}
        </Select>
        <ChannelFilter value={channel} onChange={setChannel} />
      </div>
      <ErrorBanner error={orders.error} onRetry={() => void orders.refetch()} />
      {orders.isLoading ? (
        <Spinner />
      ) : !orders.data?.items.length && pager.page === 1 ? (
        <EmptyState>{t("orders.empty")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("orders.number")}</Th>
              <Th>{t("sales.customer")}</Th>
              <Th className="hidden md:table-cell">{t("newSale.channel")}</Th>
              <Th>{t("common.status")}</Th>
              <Th className="text-right">{t("common.total")}</Th>
              <Th className="hidden lg:table-cell">{t("sales.date")}</Th>
            </tr>
          </thead>
          <tbody>
            {(orders.data?.items ?? []).map((o) => (
              <tr key={o.id} className="hover:bg-canvas">
                <Td>
                  <Link
                    to="/orders/$orderId"
                    params={{ orderId: o.id }}
                    className="font-medium text-brand-dark hover:underline"
                  >
                    {o.number}
                  </Link>
                </Td>
                <Td>
                  {o.buyer.name}
                  <span className="block text-xs text-muted">
                    {o.buyer.phone}
                  </span>
                </Td>
                <Td className="hidden md:table-cell">
                  {t(`salesChannels.${o.channel}`)}
                </Td>
                <Td>
                  <Badge tone={ORDER_TONE[o.status]}>
                    {t(`orders.status.${o.status}`)}
                  </Badge>
                </Td>
                <Td className="text-right tabular-nums">
                  {formatMoney(o.total, locale())}
                </Td>
                <Td className="hidden lg:table-cell">
                  {formatDateTime(o.created_at, locale())}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        {...serverPagination(pager, orders.data, orders.isPlaceholderData)}
      />
    </>
  );
}

export function OrderDetailPage({ orderId }: { orderId: string }) {
  const { t } = useTranslation();
  const shop = useShop();
  const toast = useToast();
  const order = useOrder(orderId);
  const cancel = useCancelOrder();
  const confirmPaid = useConfirmManualPayment();
  if (order.isLoading) return <Spinner />;
  if (!order.data)
    return (
      <ErrorBanner error={order.error} onRetry={() => void order.refetch()} />
    );
  const o = order.data;
  const open = o.status === "placed" || o.status === "awaiting_payment";
  const pending = o.payments.some(
    (p) =>
      p.status === "pending" &&
      p.method !== "paypal" &&
      p.method !== "bank_transfer",
  );
  const manualWaiting = o.payments.some(
    (p) =>
      p.status === "pending" &&
      (p.method === "paypal" || p.method === "bank_transfer"),
  );

  return (
    <>
      <PageHeader
        title={t("orders.one", { number: o.number })}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={ORDER_TONE[o.status]}>
              {t(`orders.status.${o.status}`)}
            </Badge>
            <span>{formatDateTime(o.created_at, locale())}</span>
            {o.status === "awaiting_payment" && o.expires_at && (
              <span>
                ·{" "}
                {t("orders.until", {
                  time: formatDateTime(o.expires_at, locale()),
                })}
              </span>
            )}
          </span>
        }
        actions={
          <>
            {o.sale && (
              <Link
                to="/r/$token"
                params={{ token: o.sale.receipt_token }}
                target="_blank"
              >
                <Button variant="secondary">
                  <Receipt className="size-4" aria-hidden />
                  {t("orders.receipt", { number: o.sale.receipt_number })}
                </Button>
              </Link>
            )}
            {manualWaiting && shop.can("sales.orders.manage") && (
              <Button
                loading={confirmPaid.isPending}
                onClick={() =>
                  confirm(t("orders.confirmPaymentAsk")) &&
                  confirmPaid.mutate(o.id, {
                    onSuccess: () => toast(t("orders.paymentConfirmed")),
                  })
                }
              >
                {t("orders.confirmPayment")}
              </Button>
            )}
            {open && shop.can("sales.orders.manage") && (
              <Button
                variant="ghost"
                disabled={pending}
                title={pending ? t("orders.paymentInProgress") : undefined}
                loading={cancel.isPending}
                onClick={() =>
                  confirm(t("orders.cancelConfirm")) &&
                  cancel.mutate(
                    { id: o.id },
                    { onSuccess: () => toast(t("orders.cancelled")) },
                  )
                }
              >
                {t("orders.cancel")}
              </Button>
            )}
          </>
        }
      />
      <ErrorBanner error={cancel.error ?? confirmPaid.error} />
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <div className="flex flex-col gap-6">
          <Table>
            <thead>
              <tr>
                <Th>{t("products.variant")}</Th>
                <Th className="text-right">{t("receipt.qty")}</Th>
                <Th className="text-right">{t("orders.unitPrice")}</Th>
                <Th className="text-right">{t("common.total")}</Th>
              </tr>
            </thead>
            <tbody>
              {o.lines.map((l) => (
                <tr key={l.variant_id}>
                  <Td>
                    <span className="flex items-center gap-3">
                      <LineThumb src={l.image} />
                      {l.product_id ? (
                        <Link
                          to="/products/$productId"
                          params={{ productId: l.product_id }}
                          className="hover:underline"
                        >
                          {l.label}
                        </Link>
                      ) : (
                        l.label
                      )}
                      {Number(l.tax_rate) > 0 && (
                        <span className="text-xs text-muted">
                          {t("common.vatRate", { rate: Number(l.tax_rate) })}
                        </span>
                      )}
                    </span>
                  </Td>
                  <Td className="text-right tabular-nums">{l.quantity}</Td>
                  <Td className="text-right tabular-nums">
                    {formatMoney(l.unit_price, locale())}
                  </Td>
                  <Td className="text-right tabular-nums">
                    {formatMoney(l.total, locale())}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
          {o.delivery && (
            <Card>
              <CardTitle>{t("delivery.title")}</CardTitle>
              <p className="text-sm">
                {o.delivery.line}
                <br />
                {o.delivery.city}
                {o.delivery.country ? `, ${o.delivery.country}` : ""}
                {o.delivery.landmark && (
                  <span className="mt-1 block text-muted">
                    {t("delivery.landmark")} : {o.delivery.landmark}
                  </span>
                )}
              </p>
            </Card>
          )}
          {o.delivery && o.status === "paid" && !o.pay_on_delivery && (
            <ShipmentCard order={o} />
          )}
          {o.pay_on_delivery &&
            (open || (o.status === "paid" && o.courier_fee)) && (
              <CourierCard order={o} open={open} />
            )}
          <Card>
            <CardTitle>{t("payments.title")}</CardTitle>
            {o.payments.length === 0 ? (
              <p className="text-sm text-muted">{t("orders.noPayment")}</p>
            ) : (
              <ul className="flex flex-col divide-y divide-line text-sm">
                {o.payments.map((p) => (
                  <li key={p.id} className="flex justify-between gap-3 py-2">
                    <span>
                      {t(`salePaymentMethods.${p.method}`)}
                      <span className="block text-xs text-muted">
                        {formatDateTime(
                          p.confirmed_at ?? p.created_at,
                          locale(),
                        )}
                        {p.failure_reason ? ` · ${p.failure_reason}` : ""}
                      </span>
                    </span>
                    <span className="flex items-center gap-2">
                      <span className="tabular-nums">
                        {formatMoney(p.amount, locale())}
                      </span>
                      <Badge tone={PAYMENT_TONE[p.status]}>
                        {t(`payments.status.${p.status}`)}
                      </Badge>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
        <Card>
          <dl className="flex flex-col gap-3 text-sm">
            <div>
              <dt className="text-muted">{t("sales.customer")}</dt>
              <dd className="font-medium">
                <Link
                  to="/customers/$customerId"
                  params={{ customerId: o.buyer.customer_id }}
                  className="text-brand-dark hover:underline"
                >
                  {o.buyer.name}
                </Link>
              </dd>
            </div>
            <div>
              <dt className="text-muted">{t("receipt.phone")}</dt>
              <dd className="font-medium tabular-nums">
                <a href={`tel:${o.buyer.phone}`} className="hover:underline">
                  {o.buyer.phone}
                </a>
              </dd>
            </div>
            {o.buyer.email && (
              <div>
                <dt className="text-muted">{t("storefront.email")}</dt>
                <dd className="font-medium">
                  <a
                    href={`mailto:${o.buyer.email}`}
                    className="break-all hover:underline"
                  >
                    {o.buyer.email}
                  </a>
                </dd>
              </div>
            )}
            <div>
              <dt className="text-muted">{t("newSale.channel")}</dt>
              <dd className="font-medium">
                {t(`salesChannels.${o.channel}`)}
                {o.buyer.social_handle && o.channel !== "store" && (
                  <span className="block font-normal text-muted">
                    {o.buyer.social_handle}
                  </span>
                )}
              </dd>
            </div>
            {o.campaign_id && (
              <div>
                <dt className="text-muted">{t("orders.campaign")}</dt>
                <dd className="font-medium">{t("orders.fromPost")}</dd>
              </div>
            )}
            {o.note && (
              <div>
                <dt className="text-muted">{t("stock.note")}</dt>
                <dd>{o.note}</dd>
              </div>
            )}
            {o.status === "out_of_stock" && (
              <p className="rounded-md bg-danger-soft px-3 py-2 text-danger">
                {t(
                  o.closed_reason === "paid_out_of_stock"
                    ? "orders.outOfStockPaidNote"
                    : "orders.outOfStockNote",
                )}
              </p>
            )}
            {o.delivery_fee && (
              <div className="flex justify-between border-t border-line pt-3">
                <dt className="text-muted">
                  {t(
                    o.delivery_option === "express"
                      ? "delivery.expressFee"
                      : "delivery.fee",
                  )}
                </dt>
                <dd className="tabular-nums">
                  {formatMoney(o.delivery_fee, locale())}
                </dd>
              </div>
            )}
            <div className="flex justify-between border-t border-line pt-3 text-base font-semibold">
              <dt>{t("common.total")}</dt>
              <dd className="tabular-nums">{formatMoney(o.total, locale())}</dd>
            </div>
            {o.tax && (
              <div className="flex justify-between text-sm text-muted">
                <dt>{t("common.excludingVat")}</dt>
                <dd className="tabular-nums">
                  {formatMoney(
                    { ...o.total, amount: o.total.amount - o.tax.amount },
                    locale(),
                  )}
                </dd>
              </div>
            )}
            {o.tax && (
              <div className="flex justify-between text-sm text-muted">
                <dt>{t("common.vatIncluded")}</dt>
                <dd className="tabular-nums">{formatMoney(o.tax, locale())}</dd>
              </div>
            )}
          </dl>
        </Card>
      </div>
    </>
  );
}

/** Paiements: every payment attempt (online, cash, mobile money) and its result. */
export function PaymentsPage() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<SalePaymentStatus | "">("");
  const pager = useCursorPager(status);
  const payments = usePayments({
    status: status || undefined,
    cursor: pager.cursor,
  });

  return (
    <>
      <PageHeader
        title={t("payments.title")}
        subtitle={t("payments.subtitle")}
      />
      <Select
        aria-label={t("common.status")}
        className="mb-4 w-56"
        value={status}
        onChange={(e) => setStatus(e.target.value as SalePaymentStatus | "")}
      >
        <option value="">{t("common.all")}</option>
        {(["confirmed", "pending", "failed"] as const).map((s) => (
          <option key={s} value={s}>
            {t(`payments.status.${s}`)}
          </option>
        ))}
      </Select>
      <ErrorBanner
        error={payments.error}
        onRetry={() => void payments.refetch()}
      />
      {payments.isLoading ? (
        <Spinner />
      ) : !payments.data?.items.length && pager.page === 1 ? (
        <EmptyState>{t("payments.empty")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("sales.date")}</Th>
              <Th>{t("newSale.method")}</Th>
              <Th>{t("common.status")}</Th>
              <Th className="text-right">{t("payments.amount")}</Th>
              <Th className="hidden md:table-cell">{t("orders.number")}</Th>
            </tr>
          </thead>
          <tbody>
            {(payments.data?.items ?? []).map((p) => (
              <tr key={p.id}>
                <Td>
                  {formatDateTime(p.confirmed_at ?? p.created_at, locale())}
                </Td>
                <Td>{t(`salePaymentMethods.${p.method}`)}</Td>
                <Td>
                  <Badge tone={PAYMENT_TONE[p.status]}>
                    {t(`payments.status.${p.status}`)}
                  </Badge>
                </Td>
                <Td className="text-right tabular-nums">
                  {formatMoney(p.amount, locale())}
                </Td>
                <Td className="hidden md:table-cell">
                  <Link
                    to="/orders/$orderId"
                    params={{ orderId: p.order_id }}
                    className="text-brand-dark hover:underline"
                  >
                    {t("payments.seeOrder")}
                  </Link>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        {...serverPagination(pager, payments.data, payments.isPlaceholderData)}
      />
    </>
  );
}

/** Payment on delivery: the link to give the courier (customer contact, address, amount, SPI QR code). */
/**
 * Côte d'Ivoire, paid on delivery. Before the courier's link exists: their phone (SPI pays them there) and
 * what they are paid. Then the link. Once the customer has paid: what the shop still owes the courier.
 */
function CourierCard({ order, open }: { order: OrderDetail; open: boolean }) {
  const { t } = useTranslation();
  const toast = useToast();
  const shopName = useShop().current?.name ?? "";
  const currency = order.total.currency;
  const assign = useAssignCourier(order.id);
  const settle = useSettleCourier(order.id);
  const phone = usePhone(useShopProfile().data?.country);
  const [fee, setFee] = useState(
    amountToInput(order.delivery_fee?.amount ?? null, currency),
  );
  const amount = parseAmount(fee, currency);
  const token = order.courier_token;
  const link = token ? `${window.location.origin}/d/${token}` : "";
  const text = t("newSale.courierText", {
    shop: shopName,
    number: order.number,
    url: link,
  });
  const owed = order.courier_fee
    ? formatMoney(order.courier_fee, locale())
    : "";

  if (!open) {
    return (
      <Card>
        <CardTitle>{t("courier.payoutTitle")}</CardTitle>
        <p className="text-sm">
          {t("courier.payoutBody", { amount: owed, phone: order.courier_phone })}
        </p>
        {order.delivered_at && (
          <p className="mt-2 text-sm font-medium text-success">
            {t("courier.deliveredOn", {
              date: formatDateTime(order.delivered_at, locale()),
            })}
          </p>
        )}
        {order.courier_settled_at ? (
          <p className="mt-2 text-sm text-muted">
            {t("courier.payoutDone", {
              date: formatDateTime(order.courier_settled_at, locale()),
            })}
          </p>
        ) : (
          <>
            <p className="mt-2 text-sm text-warning">
              {t("courier.payoutDue")}
            </p>
            <Button
              className="mt-3"
              size="sm"
              loading={settle.isPending}
              onClick={() => settle.mutate()}
            >
              {t("courier.payoutMark")}
            </Button>
            <ErrorBanner error={settle.error} />
          </>
        )}
      </Card>
    );
  }
  return (
    <Card>
      <CardTitle>{t("courier.cardTitle")}</CardTitle>
      {!token ? (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (amount === null || !phone.valid) return;
            assign.mutate({
              phone: phone.e164,
              fee: { amount, currency },
            });
          }}
        >
          <p className="text-sm text-muted">{t("courier.setupHint")}</p>
          <PhoneField
            phone={phone}
            label={t("courier.phone")}
            hint={t("courier.phoneHint")}
          />
          <Field label={t("courier.fee")} hint={t("courier.feeHint")}>
            {(p) => (
              <Input
                {...p}
                inputMode="decimal"
                value={fee}
                onChange={(e) => setFee(e.target.value)}
              />
            )}
          </Field>
          <ErrorBanner error={assign.error} />
          <div>
            <Button
              type="submit"
              loading={assign.isPending}
              disabled={amount === null || !phone.valid}
            >
              {t("courier.generate")}
            </Button>
          </div>
        </form>
      ) : (
        <>
          <p className="mb-1 text-sm text-muted">{t("courier.cardHint")}</p>
          <p className="mb-3 text-sm">
            {t("courier.payoutBody", {
              amount: owed,
              phone: order.courier_phone,
            })}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="secondary"
              onClick={() =>
                void navigator.clipboard
                  .writeText(link)
                  .then(() => toast(t("newSale.linkCopied")))
              }
            >
              {t("newSale.copyLink")}
            </Button>
            <a
              href={`https://wa.me/?text=${encodeURIComponent(text)}`}
              target="_blank"
              rel="noreferrer"
            >
              <Button size="sm">{t("newSale.sendCourierWhatsApp")}</Button>
            </a>
            <a href={link} target="_blank" rel="noreferrer">
              <Button size="sm" variant="ghost">
                {t("newSale.openLink")}
              </Button>
            </a>
          </div>
        </>
      )}
    </Card>
  );
}

const CARRIERS = [
  "Colissimo",
  "La Poste",
  "Chronopost",
  "Mondial Relay",
  "DHL",
  "UPS",
  "FedEx",
  "DPD",
  "GLS",
];

/**
 * Delivered orders: the carrier and tracking code, given by the owner or a seller. Saving them emails the
 * customer (Europe) with this information; the customer's order page shows it too.
 */
function ShipmentCard({ order }: { order: OrderDetail }) {
  const { t } = useTranslation();
  const toast = useToast();
  const ship = useShipOrder(order.id);
  const [carrier, setCarrier] = useState(order.carrier ?? "");
  const [code, setCode] = useState(order.tracking_code ?? "");
  const [url, setUrl] = useState(order.tracking_url ?? "");
  const link = url.trim();
  const linkValid = !link || /^https:\/\/\S+$/.test(link);
  const valid = carrier.trim() && code.trim() && linkValid;
  const email = order.buyer.email;
  return (
    <Card>
      <CardTitle>{t("shipment.title")}</CardTitle>
      {order.shipped_at && (
        <p className="mb-2 text-sm text-brand-dark">
          {t("shipment.done", {
            carrier: order.carrier,
            code: order.tracking_code,
            date: formatDateTime(order.shipped_at, locale()),
          })}
        </p>
      )}
      <p className="mb-3 text-sm text-muted">
        {email
          ? t("shipment.hint", { email })
          : t("shipment.noEmail")}
      </p>
      <form
        className="grid gap-3 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!valid) return;
          ship.mutate(
            {
              carrier: carrier.trim(),
              tracking_code: code.trim(),
              tracking_url: link || null,
            },
            { onSuccess: () => toast(t("shipment.saved")) },
          );
        }}
      >
        <Field label={t("shipment.carrier")}>
          {(p) => (
            <>
              <Input
                {...p}
                list="carriers"
                maxLength={60}
                value={carrier}
                onChange={(e) => setCarrier(e.target.value)}
              />
              <datalist id="carriers">
                {CARRIERS.map((c) => (
                  <option key={c} value={c} />
                ))}
              </datalist>
            </>
          )}
        </Field>
        <Field label={t("shipment.code")}>
          {(p) => (
            <Input
              {...p}
              maxLength={80}
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
          )}
        </Field>
        <Field
          label={t("shipment.url")}
          optional
          error={linkValid ? undefined : t("shipment.urlInvalid")}
          className="sm:col-span-2"
        >
          {(p) => (
            <Input
              {...p}
              inputMode="url"
              maxLength={300}
              placeholder="https://"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          )}
        </Field>
        <div className="sm:col-span-2">
          <ErrorBanner error={ship.error} />
          <Button
            type="submit"
            loading={ship.isPending}
            disabled={!valid}
            className="mt-2"
          >
            {t(order.shipped_at ? "shipment.update" : "shipment.save")}
          </Button>
        </div>
      </form>
    </Card>
  );
}

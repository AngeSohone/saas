import { formatMoney } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { locale } from "@/i18n";
import type { useRecentOrders, useRecentSales } from "@/lib/sales-queries";

type OrderItem = NonNullable<
  ReturnType<typeof useRecentOrders>["data"]
>["items"][number];
type SaleItem = NonNullable<
  ReturnType<typeof useRecentSales>["data"]
>["items"][number];

export type FeedEntry =
  | { kind: "order"; at: string; id: string; order: OrderItem }
  | { kind: "sale"; at: string; id: string; sale: SaleItem }
  | { kind: "delivery"; at: string; id: string; order: OrderItem };

/** Orders the courier has handed over, for the owner: `delivered_at` is the moment that happened. */
export function deliveredOrders(orders: readonly OrderItem[]): OrderItem[] {
  return orders
    .filter((o) => !!o.delivered_at)
    .sort((a, b) => ((a.delivered_at ?? "") < (b.delivered_at ?? "") ? 1 : -1));
}

/** "2 × Wax, 1 × Casquette": what was sold, briefly. */
export function summarise(sale: {
  lines: { quantity: number; label: string }[];
}): string {
  return sale.lines.map((l) => `${l.quantity} × ${l.label}`).join(", ");
}

/**
 * One feed of what happened, newest first: the customers' own orders (an order rung up in the shop is not
 * news to the seller who rang it) and, for owners, every paid sale.
 */
export function buildFeed(
  orders: readonly OrderItem[],
  sales: readonly SaleItem[],
  owner = false,
): FeedEntry[] {
  return [
    ...(owner ? deliveredOrders(orders) : []).map((order): FeedEntry => ({
      kind: "delivery",
      at: order.delivered_at ?? order.created_at,
      id: `d-${order.id}`,
      order,
    })),
    ...orders
      .filter((o) => o.channel !== "store")
      .map((order): FeedEntry => ({
        kind: "order",
        at: order.created_at,
        id: `o-${order.id}`,
        order,
      })),
    ...sales.map((sale): FeedEntry => ({
      kind: "sale",
      at: sale.paid_at,
      id: `s-${sale.id}`,
      sale,
    })),
  ].sort((a, b) => (a.at < b.at ? 1 : a.at > b.at ? -1 : 0));
}

/** A line of the feed: an order links to its page; sellers see no amounts. */
export function FeedItem({
  entry,
  owner,
  onNavigate,
}: {
  entry: FeedEntry;
  owner: boolean;
  onNavigate?: () => void;
}) {
  const { t } = useTranslation();
  if (entry.kind === "delivery") {
    const o = entry.order;
    return (
      <Link
        to="/orders/$orderId"
        params={{ orderId: o.id }}
        onClick={onNavigate}
        className="block"
      >
        <div className="font-medium">
          <span className="mr-2 rounded-full bg-brand-soft px-2 py-0.5 text-xs">
            {t("notifications.kindDelivery")}
          </span>
          {o.number} · {o.buyer.name}
        </div>
        <div className="text-muted">{summarise(o)}</div>
        <div className="text-xs text-muted">
          {new Date(entry.at).toLocaleString(locale())}
        </div>
      </Link>
    );
  }
  if (entry.kind === "order") {
    const o = entry.order;
    return (
      <Link
        to="/orders/$orderId"
        params={{ orderId: o.id }}
        onClick={onNavigate}
        className="block"
      >
        <div className="flex items-baseline justify-between gap-3">
          <span className="font-medium">
            <span className="mr-2 rounded-full bg-brand-soft px-2 py-0.5 text-xs">
              {t("notifications.kindOrder")}
            </span>
            {o.number} · {o.buyer.name}
          </span>
          {owner && (
            <span className="font-medium">
              {formatMoney(o.total, locale())}
            </span>
          )}
        </div>
        <div className="text-muted">{summarise(o)}</div>
        <div className="text-xs text-muted">
          {new Date(o.created_at).toLocaleString(locale())} ·{" "}
          {t(`salesChannels.${o.channel}`)} · {t(`orders.status.${o.status}`)}
          {o.pay_on_delivery && ` · ${t("notifications.onDelivery")}`}
        </div>
      </Link>
    );
  }
  const s = entry.sale;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <span className="font-medium">
          <span className="mr-2 rounded-full bg-brand-soft px-2 py-0.5 text-xs">
            {t("notifications.kindSale")}
          </span>
          {s.buyer.name}
        </span>
        <span className="font-medium">{formatMoney(s.total, locale())}</span>
      </div>
      <div className="text-muted">{summarise(s)}</div>
      <div className="text-xs text-muted">
        {new Date(s.paid_at).toLocaleString(locale())} ·{" "}
        {t(`salesChannels.${s.channel}`)} ·{" "}
        {t(`salePaymentMethods.${s.payment_method}`)}
      </div>
    </div>
  );
}

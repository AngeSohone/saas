import { formatMoney } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { Bell } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  buildFeed,
  deliveredOrders,
  FeedItem,
  summarise,
} from "@/components/notification-feed";
import { useToast } from "@/components/toast";
import { Button, Dialog } from "@/components/ui";
import { locale } from "@/i18n";
import { useRecentOrders, useRecentSales } from "@/lib/sales-queries";
import { useShop } from "@/shop";

export { summarise };

/** Sales paid since the owner last looked, kept per shop and user on this device. */
function useSeen(shopId: string, userId: string, kind = "sales") {
  const storageKey = `gnango.${kind}-seen.${shopId}.${userId}`;
  const [seen, setSeen] = useState<string | null>(() =>
    localStorage.getItem(storageKey),
  );
  useEffect(() => setSeen(localStorage.getItem(storageKey)), [storageKey]);
  return {
    seen,
    markSeen: (at: string) => {
      localStorage.setItem(storageKey, at);
      setSeen(at);
    },
  };
}

/**
 * The bell. Owners and sellers are told when a customer places an order (the stock is then held for them).
 * Owners also see every paid sale (in the shop or online, by any seller) with its amount: sellers see no
 * revenue notifications.
 */
export function SaleNotifications({
  announce = false,
}: {
  announce?: boolean;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const shop = useShop();
  const owner = shop.can("account.members.manage");
  const shopId = shop.current?.shop_id ?? "";
  const userId = shop.me?.userId ?? "";
  const sales = useRecentSales(owner);
  const orders = useRecentOrders();
  const salesSeen = useSeen(shopId, userId);
  const ordersSeen = useSeen(shopId, userId, "orders");
  const deliveriesSeen = useSeen(shopId, userId, "deliveries");
  const [open, setOpen] = useState(false);
  const items = sales.data?.items ?? [];
  // only the 10 most recent: the page "all notifications" has the rest
  const feed = buildFeed(
    orders.data?.items ?? [],
    owner ? items : [],
    owner,
  ).slice(0, 10);
  // an order rung up in the shop by a seller is not news to them: only the customers' own orders
  const placed = (orders.data?.items ?? []).filter(
    (o) => o.channel !== "store",
  );
  const delivered = owner ? deliveredOrders(orders.data?.items ?? []) : [];
  const latestDelivery = delivered[0]?.delivered_at ?? undefined;
  const latest = items[0]?.paid_at;
  const latestOrder = placed[0]?.created_at;
  // the first time on this device nothing is "new": only what happens from now on
  useEffect(() => {
    if (owner && salesSeen.seen === null && sales.data)
      salesSeen.markSeen(latest ?? new Date().toISOString());
  }, [owner, salesSeen.seen, sales.data, latest]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (ordersSeen.seen === null && orders.data)
      ordersSeen.markSeen(latestOrder ?? new Date().toISOString());
  }, [ordersSeen.seen, orders.data, latestOrder]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (owner && deliveriesSeen.seen === null && orders.data)
      deliveriesSeen.markSeen(latestDelivery ?? new Date().toISOString());
  }, [owner, deliveriesSeen.seen, orders.data, latestDelivery]); // eslint-disable-line react-hooks/exhaustive-deps
  const freshDeliveries = delivered.filter(
    (o) =>
      deliveriesSeen.seen !== null &&
      (o.delivered_at ?? "") > deliveriesSeen.seen,
  );
  const fresh = items.filter(
    (s) => salesSeen.seen !== null && s.paid_at > salesSeen.seen,
  );
  const freshOrders = placed.filter(
    (o) => ordersSeen.seen !== null && o.created_at > ordersSeen.seen,
  );
  const count = fresh.length + freshOrders.length + freshDeliveries.length;

  const announced = useRef<string | null>(null);
  useEffect(() => {
    if (!announce) return;
    const order = freshOrders[0];
    const sale = fresh[0];
    const delivery = freshDeliveries[0];
    if (delivery && announced.current !== `d-${delivery.id}`) {
      announced.current = `d-${delivery.id}`;
      toast(
        t("notifications.deliveryToast", {
          number: delivery.number,
          customer: delivery.buyer.name,
        }),
      );
    } else if (order && announced.current !== order.id) {
      announced.current = order.id;
      toast(
        t("notifications.orderToast", {
          customer: order.buyer.name,
          items: summarise(order),
        }),
      );
    } else if (sale && announced.current !== sale.id) {
      announced.current = sale.id;
      toast(
        t("notifications.toast", {
          customer: sale.buyer.name,
          total: formatMoney(sale.total, locale()),
        }),
      );
    }
  }, [announce, fresh, freshOrders, freshDeliveries, toast, t]);

  const show = () => {
    setOpen(true);
    if (latest) salesSeen.markSeen(latest);
    if (latestOrder) ordersSeen.markSeen(latestOrder);
    if (latestDelivery) deliveriesSeen.markSeen(latestDelivery);
  };
  return (
    <>
      <button
        type="button"
        onClick={show}
        aria-label={t("notifications.bell", { count })}
        className="relative rounded-md p-2 text-muted hover:bg-canvas"
      >
        <Bell className="size-5" aria-hidden />
        {count > 0 && (
          <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-danger px-1 text-center text-[10px] font-semibold leading-4 text-white">
            {count}
          </span>
        )}
      </button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={t("notifications.title")}
        footer={
          <Button variant="secondary" onClick={() => setOpen(false)}>
            {t("common.close")}
          </Button>
        }
      >
        {feed.length === 0 ? (
          <p className="text-sm text-muted">{t("notifications.noOrders")}</p>
        ) : (
          <ul className="flex flex-col divide-y divide-line">
            {feed.map((e) => (
              <li key={e.id} className="py-3 text-sm">
                <FeedItem
                  entry={e}
                  owner={owner}
                  onNavigate={() => setOpen(false)}
                />
              </li>
            ))}
          </ul>
        )}
        <Link
          to="/notifications"
          onClick={() => setOpen(false)}
          className="mt-4 block text-center text-sm font-medium text-brand-text"
        >
          {t("notifications.all")}
        </Link>
      </Dialog>
    </>
  );
}

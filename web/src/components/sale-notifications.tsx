import { formatMoney } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { Bell } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Button, Dialog } from "@/components/ui";
import { locale } from "@/i18n";
import { useRecentOrders, useRecentSales } from "@/lib/sales-queries";
import { useShop } from "@/shop";

/** "2 × Wax, 1 × Casquette": what was sold, briefly. */
export function summarise(sale: {
  lines: { quantity: number; label: string }[];
}): string {
  return sale.lines.map((l) => `${l.quantity} × ${l.label}`).join(", ");
}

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
  const [open, setOpen] = useState(false);
  const items = sales.data?.items ?? [];
  // an order rung up in the shop by a seller is not news to them: only the customers' own orders
  const placed = (orders.data?.items ?? []).filter(
    (o) => o.channel !== "store",
  );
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
  const fresh = items.filter(
    (s) => salesSeen.seen !== null && s.paid_at > salesSeen.seen,
  );
  const freshOrders = placed.filter(
    (o) => ordersSeen.seen !== null && o.created_at > ordersSeen.seen,
  );
  const count = fresh.length + freshOrders.length;

  const announced = useRef<string | null>(null);
  useEffect(() => {
    if (!announce) return;
    const order = freshOrders[0];
    const sale = fresh[0];
    if (order && announced.current !== order.id) {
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
  }, [announce, fresh, freshOrders, toast, t]);

  const show = () => {
    setOpen(true);
    if (latest) salesSeen.markSeen(latest);
    if (latestOrder) ordersSeen.markSeen(latestOrder);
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
        <h3 className="mb-1 text-sm font-semibold">
          {t("notifications.ordersTitle")}
        </h3>
        {placed.length === 0 ? (
          <p className="mb-4 text-sm text-muted">
            {t("notifications.noOrders")}
          </p>
        ) : (
          <ul className="mb-4 flex flex-col divide-y divide-line">
            {placed.map((o) => (
              <li key={o.id} className="py-3 text-sm">
                <Link
                  to="/orders/$orderId"
                  params={{ orderId: o.id }}
                  onClick={() => setOpen(false)}
                  className="block"
                >
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="font-medium">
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
                    {t(`salesChannels.${o.channel}`)} ·{" "}
                    {t(`orders.status.${o.status}`)}
                    {o.pay_on_delivery && ` · ${t("notifications.onDelivery")}`}
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        )}
        {owner && (
          <>
            <h3 className="mb-1 text-sm font-semibold">
              {t("notifications.salesTitle")}
            </h3>
            {items.length === 0 ? (
              <p className="text-sm text-muted">{t("notifications.empty")}</p>
            ) : (
              <ul className="flex flex-col divide-y divide-line">
                {items.map((s) => (
                  <li key={s.id} className="py-3 text-sm">
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="font-medium">{s.buyer.name}</span>
                      <span className="font-medium">
                        {formatMoney(s.total, locale())}
                      </span>
                    </div>
                    <div className="text-muted">{summarise(s)}</div>
                    <div className="text-xs text-muted">
                      {new Date(s.paid_at).toLocaleString(locale())} ·{" "}
                      {t(`salesChannels.${s.channel}`)} ·{" "}
                      {t(`salePaymentMethods.${s.payment_method}`)}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </Dialog>
    </>
  );
}

import { formatMoney, type Sale } from "@gnango/api-client";
import { Bell } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Button, Dialog } from "@/components/ui";
import { locale } from "@/i18n";
import { useRecentSales } from "@/lib/sales-queries";
import { useShop } from "@/shop";

/** "2 × Wax, 1 × Casquette": what was sold, briefly. */
export function summarise(sale: Pick<Sale, "lines">): string {
  return sale.lines.map((l) => `${l.quantity} × ${l.label}`).join(", ");
}

/** Sales paid since the owner last looked, kept per shop and user on this device. */
function useSeen(shopId: string, userId: string) {
  const storageKey = `gnango.sales-seen.${shopId}.${userId}`;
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
 * The owner's bell: every paid sale (in the shop or online, by any seller) appears with the customer, the
 * products and quantities and the amount. Owners only: sellers see no revenue notifications.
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
  const sales = useRecentSales(owner);
  const { seen, markSeen } = useSeen(
    shop.current?.shop_id ?? "",
    shop.me?.userId ?? "",
  );
  const [open, setOpen] = useState(false);
  const items = sales.data?.items ?? [];
  const latest = items[0]?.paid_at;
  // the first time on this device nothing is "new": only what is paid from now on
  useEffect(() => {
    if (owner && seen === null && sales.data)
      markSeen(latest ?? new Date().toISOString());
  }, [owner, seen, sales.data, latest]); // eslint-disable-line react-hooks/exhaustive-deps
  const fresh = items.filter((s) => seen !== null && s.paid_at > seen);

  const announced = useRef<string | null>(null);
  useEffect(() => {
    if (!announce || !fresh.length) return;
    const newest = fresh[0]!;
    if (announced.current === newest.id) return;
    announced.current = newest.id;
    toast(
      t("notifications.toast", {
        customer: newest.buyer.name,
        total: formatMoney(newest.total, locale()),
      }),
    );
  }, [announce, fresh, toast, t]);

  if (!owner) return null;
  const show = () => {
    setOpen(true);
    if (latest) markSeen(latest);
  };
  return (
    <>
      <button
        type="button"
        onClick={show}
        aria-label={t("notifications.bell", { count: fresh.length })}
        className="relative rounded-md p-2 text-muted hover:bg-canvas"
      >
        <Bell className="size-5" aria-hidden />
        {fresh.length > 0 && (
          <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-danger px-1 text-center text-[10px] font-semibold leading-4 text-white">
            {fresh.length}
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
      </Dialog>
    </>
  );
}

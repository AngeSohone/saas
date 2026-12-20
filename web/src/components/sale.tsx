import { formatMoney } from "@gnango/api-client";
import { BadgePercent } from "lucide-react";
import { useTranslation } from "react-i18next";

import { locale } from "@/i18n";

type Money = { amount: number; currency: "XOF" | "EUR" | "USD" };

/** "-20 % · Black Friday": the sale running on a product. */
export function SaleBadge({
  sale,
}: {
  sale?: { percent: number; label?: string | null } | null;
}) {
  const { t } = useTranslation();
  if (!sale) return null;
  return (
    <span className="inline-flex w-fit items-center gap-1 rounded-full bg-danger-soft px-2 py-0.5 text-xs font-semibold text-danger">
      <BadgePercent className="size-3" aria-hidden />
      {t("sale.badge", { percent: sale.percent })}
      {sale.label ? ` · ${sale.label}` : ""}
    </span>
  );
}

/** The price paid now, with the price before the sale struck through. */
export function SalePrice({
  price,
  compareAt,
}: {
  price: Money;
  compareAt?: Money | null;
}) {
  return (
    <>
      {compareAt && (
        <span className="mr-1.5 text-sm font-normal text-muted line-through">
          {formatMoney(compareAt, locale())}
        </span>
      )}
      {formatMoney(price, locale())}
    </>
  );
}

import { LineThumb } from "@/components/line-thumb";
import { formatMoney, type Receipt } from "@gnango/api-client";
import { Download, MessageCircle, Printer, Share2 } from "lucide-react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import { Button, Card, PageLoader } from "@/components/ui";
import { locale } from "@/i18n";
import { receiptPdfUrl, useReceipt } from "@/lib/sales-queries";
import { formatDateTime } from "@/lib/utils";

import { PublicNotFound } from "./layout";

/** `/r/{token}`: the receipt of a sale, for the customer and whoever they share it with. */
export function ReceiptPage({ token }: { token: string }) {
  const receipt = useReceipt(token);
  if (receipt.isLoading) return <PageLoader />;
  if (!receipt.data) return <PublicNotFound />;
  return <ReceiptView token={token} receipt={receipt.data} />;
}

export function shareText(receipt: Receipt, url: string, t: TFunction) {
  return t("receipt.shareText", {
    shop: receipt.shop.name,
    number: receipt.sale.receipt_number,
    total: formatMoney(receipt.sale.total, locale()),
    url,
  });
}

function ReceiptView({ token, receipt }: { token: string; receipt: Receipt }) {
  const { t } = useTranslation();
  const { sale, shop } = receipt;
  const url = window.location.href;
  const text = shareText(receipt, url, t);
  const share = async () => {
    if (navigator.share) {
      try {
        await navigator.share({
          title: t("receipt.title", { number: sale.receipt_number }),
          text,
          url,
        });
        return;
      } catch {
        return; // cancelled
      }
    }
    await navigator.clipboard?.writeText(url);
  };

  return (
    <div className="mx-auto flex max-w-lg flex-col gap-4">
      <Card className="print:border-0 print:shadow-none">
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            <h1 className="font-display text-xl font-semibold">{shop.name}</h1>
            <p className="text-sm text-muted">
              {t("receipt.title", { number: sale.receipt_number })}
            </p>
            <p className="text-sm text-muted">
              {t("receipt.order", { number: sale.order_number })} ·{" "}
              {formatDateTime(sale.paid_at, locale())}
            </p>
          </div>
        </div>
        <dl className="mb-4 grid grid-cols-[7rem_1fr] gap-y-1 text-sm">
          <dt className="text-muted">{t("receipt.customer")}</dt>
          <dd className="font-medium">{sale.buyer.name}</dd>
          <dt className="text-muted">{t("receipt.phone")}</dt>
          <dd className="font-medium tabular-nums">{sale.buyer.phone}</dd>
          <dt className="text-muted">{t("receipt.channel")}</dt>
          <dd className="font-medium">{t(`salesChannels.${sale.channel}`)}</dd>
          <dt className="text-muted">{t("receipt.payment")}</dt>
          <dd className="font-medium">
            {t(`salePaymentMethods.${sale.payment_method}`)}
          </dd>
        </dl>
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-line text-left text-muted">
              <th className="py-2 font-medium">{t("receipt.item")}</th>
              <th className="py-2 text-right font-medium">
                {t("receipt.qty")}
              </th>
              <th className="py-2 text-right font-medium">
                {t("common.total")}
              </th>
            </tr>
          </thead>
          <tbody>
            {sale.lines.map((l) => (
              <tr key={l.variant_id} className="border-b border-line/60">
                <td className="py-2">
                  <span className="flex items-center gap-3">
                    <LineThumb src={l.image} />
                    <span>
                      {l.label}
                      <span className="block text-xs text-muted">
                        {formatMoney(l.unit_price, locale())}
                      </span>
                    </span>
                  </span>
                </td>
                <td className="py-2 text-right tabular-nums">{l.quantity}</td>
                <td className="py-2 text-right tabular-nums">
                  {formatMoney(l.total, locale())}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {sale.delivery_fee && (
          <div className="mt-2 flex justify-between text-sm text-muted">
            <span>
              {t(
                sale.delivery_option === "express"
                  ? "delivery.expressFee"
                  : "delivery.fee",
              )}
            </span>
            <span className="tabular-nums">
              {formatMoney(sale.delivery_fee, locale())}
            </span>
          </div>
        )}
        <div className="mt-3 flex justify-between text-lg font-semibold">
          <span>{t("receipt.paid")}</span>
          <span className="tabular-nums">
            {formatMoney(sale.total, locale())}
          </span>
        </div>
        {sale.tax && (
          <div className="mt-1 flex justify-between text-sm text-muted">
            <span>{t("common.excludingVat")}</span>
            <span className="tabular-nums">
              {formatMoney(
                { ...sale.total, amount: sale.total.amount - sale.tax.amount },
                locale(),
              )}
            </span>
          </div>
        )}
        {sale.tax && (
          <div className="flex justify-between text-sm text-muted">
            <span>{t("common.vatIncluded")}</span>
            <span className="tabular-nums">
              {formatMoney(sale.tax, locale())}
            </span>
          </div>
        )}

        <p className="mt-4 text-xs text-muted">{t("receipt.keep")}</p>
      </Card>
      <div className="flex flex-wrap gap-2 print:hidden">
        <a href={receiptPdfUrl(token)} target="_blank" rel="noreferrer">
          <Button variant="secondary">
            <Download className="size-4" aria-hidden />
            {t("receipt.pdf")}
          </Button>
        </a>
        <a
          href={`https://wa.me/?text=${encodeURIComponent(text)}`}
          target="_blank"
          rel="noreferrer"
        >
          <Button variant="secondary">
            <MessageCircle className="size-4" aria-hidden />
            {t("receipt.whatsapp")}
          </Button>
        </a>
        <Button variant="secondary" onClick={() => void share()}>
          <Share2 className="size-4" aria-hidden />
          {t("receipt.share")}
        </Button>
        <Button variant="ghost" onClick={() => window.print()}>
          <Printer className="size-4" aria-hidden />
          {t("receipt.print")}
        </Button>
      </div>
    </div>
  );
}

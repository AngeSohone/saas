import { type SalePaymentMethod } from "@gnango/api-client";
import { Copy, MessageCircle } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Badge, Button, Card, CardTitle, Input, Select } from "@/components/ui";
import { groupLink } from "@/components/whatsapp-group-share";
import { config } from "@/config";
import { useStorefront } from "@/lib/sales-queries";
import { variantName } from "@/lib/utils";
import { useShop } from "@/shop";

interface Variant {
  id: string;
  sku: string;
  attributes: Record<string, string>;
  title?: string | null;
}

/**
 * The payment page of a product, ready to share: the customer chooses the quantity, then pays by SPI or card
 * (whatever the shop offers). A link to copy, a WhatsApp message, and a QR code to show.
 */
export function ProductPayLink({
  productId,
  name,
  variants,
}: {
  productId: string;
  name: string;
  variants: Variant[];
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const shopId = useShop().current?.shop_id ?? "";
  const page = useStorefront(shopId, productId);
  const [variantId, setVariantId] = useState("");
  if (!shopId) return null;

  const query = variantId ? `?v=${variantId}` : "";
  const link = `${window.location.origin}/p/${shopId}/${productId}${query}`;
  const api = (config.apiBaseUrl || window.location.origin).replace(/\/$/, "");
  const qr = `${api}/api/v1/public/shops/${shopId}/products/${productId}/qr.svg${query}`;
  const methods = page.data?.methods ?? [];
  const label = (v: Variant) => variantName(v);
  // the share page carries the preview card (image, name, price) that chat apps show
  const shared = groupLink(link) ?? link;
  const text = `*${name}*\n\n${t("social.group.cta")}\n${shared}`;

  return (
    <Card>
      <CardTitle>{t("products.pay.title")}</CardTitle>
      <p className="mb-3 text-sm text-muted">{t("products.pay.hint")}</p>
      {page.isError && (
        <p className="mb-3 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
          {t("products.pay.unavailable")}
        </p>
      )}
      {page.data && methods.length === 0 && (
        <p className="mb-3 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
          {t("storefront.noOnlinePayment")}
        </p>
      )}
      {methods.length > 0 && (
        <p className="mb-3 flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted">{t("products.pay.methods")}</span>
          {methods.map((m: SalePaymentMethod) => (
            <Badge key={m}>{t(`storefront.methodNames.${m}`)}</Badge>
          ))}
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-[1fr_auto]">
        <div className="flex flex-col gap-3">
          {variants.length > 1 && (
            <Select
              aria-label={t("products.pay.variant")}
              value={variantId}
              onChange={(e) => setVariantId(e.target.value)}
            >
              <option value="">{t("products.pay.anyVariant")}</option>
              {variants.map((v) => (
                <option key={v.id} value={v.id}>
                  {label(v)}
                </option>
              ))}
            </Select>
          )}
          <Input
            readOnly
            aria-label={t("products.pay.title")}
            value={link}
            onFocus={(e) => e.currentTarget.select()}
          />
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              onClick={() =>
                void navigator.clipboard
                  .writeText(link)
                  .then(() => toast(t("products.pay.copied")))
              }
            >
              <Copy className="size-4" aria-hidden />
              {t("products.pay.copy")}
            </Button>
            <a
              href={`https://wa.me/?text=${encodeURIComponent(text)}`}
              target="_blank"
              rel="noreferrer"
            >
              <Button>
                <MessageCircle className="size-4" aria-hidden />
                {t("products.pay.whatsapp")}
              </Button>
            </a>
          </div>
        </div>
        <img
          src={qr}
          alt={t("products.pay.qr")}
          className="size-32 rounded-md border border-line bg-white p-1"
        />
      </div>
    </Card>
  );
}

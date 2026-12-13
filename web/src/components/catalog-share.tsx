import { Copy, Users, MessageCircle, Share2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Button, Dialog, Input } from "@/components/ui";
import { config } from "@/config";
import { useCatalog } from "@/lib/sales-queries";
import { useShop } from "@/shop";

/**
 * Share the whole shop on social networks: one link to the catalogue, where each product has its order
 * button. The link posted goes through the preview page (shop name and photo), then reaches the catalogue.
 */
export function CatalogShare() {
  const { t } = useTranslation();
  const toast = useToast();
  const shop = useShop().current;
  const [open, setOpen] = useState(false);
  const catalog = useCatalog(open && shop ? shop.shop_id : "");
  if (!shop) return null;

  const api = (config.apiBaseUrl || window.location.origin).replace(/\/$/, "");
  const share = (ch: string) =>
    `${api}/api/v1/public/share/${shop.shop_id}?ch=${ch}`;
  const qr = `${api}/api/v1/public/shops/${shop.shop_id}/catalog/qr.svg`;
  const text = `*${shop.name}*\n\n${t("catalogShare.cta")}\n${share("whatsapp")}`;
  const count = catalog.data?.items.length;

  return (
    <>
      <Button variant="secondary" onClick={() => setOpen(true)}>
        <Share2 className="size-4" aria-hidden />
        {t("catalogShare.open")}
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={t("catalogShare.title")}
      >
        <p className="mb-3 text-sm text-muted">{t("catalogShare.hint")}</p>
        {count === 0 && (
          <p className="mb-3 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
            {t("catalogShare.empty")}
          </p>
        )}
        {count !== undefined && count > 0 && (
          <p className="mb-3 text-sm">{t("catalogShare.count", { count })}</p>
        )}
        <div className="grid gap-4 sm:grid-cols-[1fr_auto]">
          <div className="flex flex-col gap-3">
            <Input
              readOnly
              aria-label={t("catalogShare.title")}
              value={share("other")}
              onFocus={(e) => e.currentTarget.select()}
            />
            <div className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                onClick={() =>
                  void navigator.clipboard
                    .writeText(share("other"))
                    .then(() => toast(t("catalogShare.copied")))
                }
              >
                <Copy className="size-4" aria-hidden />
                {t("catalogShare.copy")}
              </Button>
              <a
                href={`https://wa.me/?text=${encodeURIComponent(text)}`}
                target="_blank"
                rel="noreferrer"
              >
                <Button>
                  <MessageCircle className="size-4" aria-hidden />
                  {t("catalogShare.whatsapp")}
                </Button>
              </a>
              <a
                href={`https://www.facebook.com/sharer/sharer.php?u=${encodeURIComponent(share("facebook"))}`}
                target="_blank"
                rel="noreferrer"
              >
                <Button variant="secondary">
                  <Users className="size-4" aria-hidden />
                  {t("catalogShare.facebook")}
                </Button>
              </a>
            </div>
            <p className="text-xs text-muted">{t("catalogShare.instagram")}</p>
          </div>
          <img
            src={qr}
            alt={t("catalogShare.qr")}
            className="size-32 rounded-md border border-line bg-white p-1"
          />
        </div>
      </Dialog>
    </>
  );
}

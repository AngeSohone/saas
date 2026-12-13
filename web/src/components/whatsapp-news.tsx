import { type Campaign, newUuid } from "@gnango/api-client";
import { Send } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Button, Dialog, ErrorBanner, Select } from "@/components/ui";
import { useNewsAudience, useSendNews } from "@/lib/sales-queries";
import { useShop } from "@/shop";

/**
 * Announce a product of the campaign directly on WhatsApp, to the shop's customers who agreed to receive its
 * news (a message approved by Meta, one per customer). Owner only. Nothing goes to a customer who did not say yes.
 */
export function WhatsAppNews({ campaign }: { campaign: Campaign }) {
  const { t } = useTranslation();
  const toast = useToast();
  const owner = useShop().can("marketing.campaigns.publish");
  const audience = useNewsAudience(owner);
  const send = useSendNews();
  const [open, setOpen] = useState(false);
  const [key, setKey] = useState(newUuid);
  const items = campaign.items.filter((i) => i.product_id);
  const [variantId, setVariantId] = useState(items[0]?.variant_id ?? "");
  const item = items.find((i) => i.variant_id === variantId) ?? items[0];
  if (!owner || !item?.product_id) return null;
  const count = audience.data?.audience ?? 0;

  const close = () => {
    setOpen(false);
    send.reset();
    setKey(newUuid()); // a new announcement is a new key
  };
  const submit = () =>
    send.mutate(
      { key, productId: item.product_id ?? "" },
      {
        onSuccess: (r) => {
          toast(t("social.news.done", { sent: r.sent, failed: r.failed }));
          close();
        },
      },
    );

  return (
    <>
      <Button
        size="sm"
        variant="ghost"
        className="justify-start"
        onClick={() => setOpen(true)}
      >
        <Send className="size-4" aria-hidden />
        {t("social.news.open", { count })}
      </Button>
      <Dialog
        open={open}
        onClose={close}
        title={t("social.news.title")}
        footer={
          <>
            <Button variant="secondary" onClick={close}>
              {t("common.cancel")}
            </Button>
            <Button
              disabled={count === 0}
              loading={send.isPending}
              onClick={submit}
            >
              <Send className="size-4" aria-hidden />
              {t("social.news.send", { count })}
            </Button>
          </>
        }
      >
        <ErrorBanner error={send.error} />
        <p className="mb-3 text-sm text-muted">{t("social.news.hint")}</p>
        {items.length > 1 && (
          <Select
            aria-label={t("social.group.product")}
            className="mb-3"
            value={item.variant_id}
            onChange={(e) => setVariantId(e.target.value)}
          >
            {items.map((i) => (
              <option key={i.variant_id} value={i.variant_id}>
                {i.title}
              </option>
            ))}
          </Select>
        )}
        <p className="rounded-md bg-brand-soft px-3 py-2 text-sm">
          {count === 0
            ? t("social.news.nobody")
            : t("social.news.audience", { count, product: item.title })}
        </p>
        <p className="mt-3 text-xs text-muted">{t("social.news.footnote")}</p>
      </Dialog>
    </>
  );
}

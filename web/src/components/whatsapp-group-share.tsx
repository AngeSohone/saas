import { type Campaign, formatMoney } from "@gnango/api-client";
import { Copy, MessageCircle, Users } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Button, Dialog, Input, Select } from "@/components/ui";
import { config } from "@/config";
import { locale } from "@/i18n";
import { useOwnSocialAccounts, useSetWhatsAppGroup } from "@/lib/queries";
import { useShop } from "@/shop";

/**
 * The link to post in the group: the preview-card page of the sales service (image, name and price for the
 * chat app), which then leads to the payment page. Built from the campaign's payment link
 * (`<web>/p/<shop>/<product>?v=<variant>&c=<campaign>`).
 */
export function groupLink(paymentLink: string): string | null {
  const url = new URL(paymentLink, window.location.origin);
  const m = url.pathname.match(/^\/p\/([^/]+)\/([^/]+)$/);
  if (!m) return null;
  const api = (config.apiBaseUrl || window.location.origin).replace(/\/$/, "");
  const query = new URLSearchParams(url.search);
  query.set("ch", "whatsapp");
  return `${api}/api/v1/public/share/${m[1]}/${m[2]}?${query.toString()}`;
}

export function messageFor(
  title: string,
  price: string,
  description: string | null,
  link: string,
  cta: string,
): string {
  const about =
    description && description !== title
      ? `\n${description.slice(0, 200)}`
      : "";
  return `*${title}*\n${price}${about}\n\n${cta}\n${link}`;
}

/** The group the owner publishes to by default (can be changed per shop in the dialog). */
export const DEFAULT_GROUP_LINK =
  "https://chat.whatsapp.com/EBFJBBZ4ft968BctaiY0xO?s=sh&p=i&iam=2";

export function isGroupLink(value: string): boolean {
  try {
    const u = new URL(value);
    return u.protocol === "https:" && u.hostname === "chat.whatsapp.com";
  } catch {
    return false;
  }
}

/**
 * The shop's WhatsApp group invite link, stored in the shop's settings (marketing service). Until the owner
 * sets one, the default group is used. `draft` is what is typed; `saved` is what the server holds.
 */
function useGroupLink() {
  const accounts = useOwnSocialAccounts(
    useShop().can("marketing.channels.manage"),
  );
  const save = useSetWhatsAppGroup();
  const saved = accounts.data?.whatsapp_group_link ?? DEFAULT_GROUP_LINK;
  const [typed, setTyped] = useState<string | null>(null);
  const draft = typed ?? saved;
  return {
    draft,
    saved,
    setDraft: (v: string) => setTyped(v.trim()),
    dirty: draft !== saved,
    saving: save.isPending,
    loading: accounts.isPending,
    save: () =>
      save.mutate(draft === DEFAULT_GROUP_LINK ? "" : draft, {
        onSuccess: () => setTyped(null),
      }),
  };
}

/** Share one product of the campaign in ONE WhatsApp group (any chat), to see how it looks and test the link. */
export function WhatsAppGroupShare({ campaign }: { campaign: Campaign }) {
  const { t } = useTranslation();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const items = campaign.items.filter(
    (i) => i.problems.length === 0 && campaign.links[i.variant_id],
  );
  const owner = useShop().can("marketing.channels.manage");
  const link_ = useGroupLink();
  const group = link_.draft;
  const validGroup = isGroupLink(group);
  const [variantId, setVariantId] = useState(items[0]?.variant_id ?? "");
  const item = items.find((i) => i.variant_id === variantId) ?? items[0];
  const listing = item ? campaign.listings[item.variant_id] : undefined;
  const link = item ? groupLink(campaign.links[item.variant_id] ?? "") : null;
  if (!owner || !item || !listing || !link) return null;
  const price = listing.price ? formatMoney(listing.price, locale()) : "";
  const text = messageFor(
    listing.title,
    price,
    listing.description,
    link,
    t("social.group.cta"),
  );
  const local = ["localhost", "127.0.0.1"].includes(new URL(link).hostname);

  return (
    <>
      <Button
        size="sm"
        variant="ghost"
        className="justify-start"
        onClick={() => setOpen(true)}
      >
        <Users className="size-4" aria-hidden />
        {t("social.group.open")}
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={t("social.group.title")}
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() =>
                void navigator.clipboard
                  .writeText(text)
                  .then(() => toast(t("social.group.copied")))
              }
            >
              <Copy className="size-4" aria-hidden />
              {t("social.group.copy")}
            </Button>
            <Button
              variant="secondary"
              disabled={!validGroup}
              onClick={() =>
                void navigator.clipboard.writeText(text).then(() => {
                  toast(t("social.group.copiedOpening"));
                  window.open(group, "_blank", "noreferrer");
                })
              }
            >
              <Users className="size-4" aria-hidden />
              {t("social.group.openGroup")}
            </Button>
            <a
              href={`https://wa.me/?text=${encodeURIComponent(text)}`}
              target="_blank"
              rel="noreferrer"
            >
              <Button>
                <MessageCircle className="size-4" aria-hidden />
                {t("social.group.send")}
              </Button>
            </a>
          </>
        }
      >
        <p className="mb-3 text-sm text-muted">{t("social.group.hint")}</p>
        <label className="mb-3 block text-sm">
          <span className="mb-1 block font-medium">
            {t("social.group.linkLabel")}
          </span>
          <Input
            value={group}
            onChange={(e) => link_.setDraft(e.target.value)}
            placeholder="https://chat.whatsapp.com/…"
            aria-invalid={!validGroup}
          />
          <span
            className={`mt-1 block text-xs ${validGroup ? "text-muted" : "text-danger"}`}
          >
            {validGroup
              ? t("social.group.linkHint")
              : t("social.group.linkBad")}
          </span>
        </label>
        {link_.dirty && (
          <Button
            size="sm"
            variant="secondary"
            className="-mt-1 mb-3"
            disabled={!validGroup || link_.saving}
            onClick={link_.save}
          >
            {t("social.group.save")}
          </Button>
        )}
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
        <div className="rounded-lg bg-[#e7ddd3] p-3">
          <div className="ml-auto max-w-[85%] rounded-lg rounded-tr-none bg-[#d9fdd3] p-2 text-[14px] text-black shadow-sm">
            <div className="mb-2 overflow-hidden rounded-md bg-white">
              {listing.images[0] && (
                <img
                  src={listing.images[0]}
                  alt=""
                  className="h-36 w-full object-cover"
                />
              )}
              <div className="p-2">
                <div className="font-medium">{listing.title}</div>
                <div className="text-xs text-black/60">
                  {[price, new URL(link).host].filter(Boolean).join(" · ")}
                </div>
              </div>
            </div>
            <p className="whitespace-pre-wrap break-words">{text}</p>
          </div>
        </div>
        <p className="mt-3 text-xs text-muted">{t("social.group.payHint")}</p>
        {local && (
          <p className="mt-1 text-xs text-warning">{t("social.group.local")}</p>
        )}
      </Dialog>
    </>
  );
}

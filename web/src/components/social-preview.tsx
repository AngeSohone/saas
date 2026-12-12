import {
  type ChannelState,
  formatMoney,
  type Listing,
  type SocialChannel,
} from "@gnango/api-client";
import {
  ChevronLeft,
  ExternalLink,
  Heart,
  ImageOff,
  MessageCircle,
  Share2,
  ShoppingBag,
  Store,
} from "lucide-react";
import { type KeyboardEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge, Button, Dialog } from "@/components/ui";
import { locale } from "@/i18n";
import { cn } from "@/lib/utils";
import { useShop } from "@/shop";

const CHANNELS: SocialChannel[] = ["facebook", "whatsapp", "tiktok"];

/**
 * How a listing will look on each social shop. The content is exactly what Gnango sends (title and
 * description cut to the networks' limits, photos in order, price, payment link); the phone frames are
 * generic mock-ups, since each network lays its own pages out and changes them over time.
 */
export function SocialPreview({
  listing,
  problems,
  channels,
  open,
  onClose,
}: {
  listing: Listing;
  problems: string[];
  channels: ChannelState[];
  open: boolean;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [channel, setChannel] = useState<SocialChannel>("facebook");
  const states = new Map(channels.map((c) => [c.channel, c]));
  const state = states.get(channel);

  const onKey = (e: KeyboardEvent, i: number) => {
    const next =
      e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : null;
    if (next === null) return;
    e.preventDefault();
    const c = CHANNELS[(next + CHANNELS.length) % CHANNELS.length]!;
    setChannel(c);
    document.getElementById(`preview-tab-${c}`)?.focus();
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={t("social.preview.title", { name: listing.title })}
      footer={
        <Button variant="secondary" onClick={onClose}>
          {t("common.close")}
        </Button>
      }
    >
      <div
        role="tablist"
        aria-label={t("social.preview.channels")}
        className="mb-4 flex gap-1 rounded-lg bg-canvas p-1"
      >
        {CHANNELS.map((c, i) => (
          <button
            key={c}
            id={`preview-tab-${c}`}
            role="tab"
            type="button"
            aria-selected={channel === c}
            aria-controls="preview-panel"
            tabIndex={channel === c ? 0 : -1}
            onClick={() => setChannel(c)}
            onKeyDown={(e) => onKey(e, i)}
            className={cn(
              "flex-1 rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
              channel === c
                ? "bg-surface text-ink shadow-sm"
                : "text-muted hover:text-ink",
            )}
          >
            {t(`social.channel.${c}`)}
          </button>
        ))}
      </div>
      <div
        id="preview-panel"
        role="tabpanel"
        aria-labelledby={`preview-tab-${channel}`}
        className="flex flex-col items-center gap-3"
      >
        <div className="flex flex-wrap justify-center gap-1">
          {problems.map((p) => (
            <Badge key={p} tone="warning">
              {t(`social.problems.${p}`)}
            </Badge>
          ))}
          {listing.description === listing.title && (
            <Badge tone="warning">{t("social.preview.noDescription")}</Badge>
          )}
          {!state?.included ? (
            <Badge>{t("social.blocked.notIncluded")}</Badge>
          ) : !state.available ? (
            <Badge>{t("social.blocked.unavailable")}</Badge>
          ) : null}
        </div>
        {channel === "facebook" && <FacebookShop listing={listing} />}
        {channel === "whatsapp" && <WhatsAppCatalog listing={listing} />}
        {channel === "tiktok" && <TikTokShop listing={listing} />}
        <p className="max-w-sm text-center text-xs text-muted">
          {t("social.preview.disclaimer")}
        </p>
      </div>
    </Dialog>
  );
}

/** A phone-sized frame; `dark` for TikTok. */
function Phone({
  dark,
  children,
}: {
  dark?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div
      className={cn(
        "w-[300px] overflow-hidden rounded-[2rem] border-[6px] border-ink/85 shadow-lg",
        dark ? "bg-[#121212] text-white" : "bg-white text-[#1c1e21]",
      )}
    >
      <div className="max-h-[520px] overflow-y-auto">{children}</div>
    </div>
  );
}

/** The listing's photos; dots switch between them (the networks show them as a swipeable carousel). */
function Photos({ images, alt }: { images: string[]; alt: string }) {
  const { t } = useTranslation();
  const [n, setN] = useState(0);
  if (!images.length)
    return (
      <div className="flex aspect-square flex-col items-center justify-center gap-2 bg-[#f0f2f5] text-[#65676b]">
        <ImageOff className="size-8" aria-hidden />
        <span className="text-xs">{t("social.problems.no_image")}</span>
      </div>
    );
  return (
    <div className="relative aspect-square bg-black">
      <img src={images[n]} alt={alt} className="size-full object-cover" />
      {images.length > 1 && (
        <div className="absolute inset-x-0 bottom-2 flex justify-center gap-1.5">
          {images.map((url, i) => (
            <button
              key={url}
              type="button"
              aria-label={t("social.preview.photo", {
                n: i + 1,
                count: images.length,
              })}
              aria-current={i === n}
              onClick={() => setN(i)}
              className={cn(
                "size-2 rounded-full ring-1 ring-black/20",
                i === n ? "bg-white" : "bg-white/50",
              )}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function usePrice(listing: Listing) {
  const { t } = useTranslation();
  return listing.price
    ? formatMoney(listing.price, locale())
    : t("social.problems.no_price");
}

const host = (url: string) => {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
};

function FacebookShop({ listing }: { listing: Listing }) {
  const { t } = useTranslation();
  const shopName = useShop().current?.name ?? "";
  const price = usePrice(listing);
  return (
    <Phone>
      <div className="flex items-center gap-2 border-b border-[#e4e6eb] px-3 py-2">
        <ChevronLeft className="size-5" aria-hidden />
        <div className="flex size-7 items-center justify-center rounded-full bg-[#e4e6eb]">
          <Store className="size-4" aria-hidden />
        </div>
        <span className="truncate text-sm font-semibold">{shopName}</span>
      </div>
      <Photos images={listing.images} alt={listing.title} />
      <div className="flex flex-col gap-2 p-3">
        <div>
          <div className="text-[15px] font-semibold leading-snug">
            {listing.title}
          </div>
          <div className="text-[15px]">{price}</div>
          {listing.brand && (
            <div className="text-xs text-[#65676b]">{listing.brand}</div>
          )}
        </div>
        <div className="flex items-center justify-center gap-2 rounded-md bg-[#1b74e4] py-2 text-sm font-semibold text-white">
          <ExternalLink className="size-4" aria-hidden />
          {t("social.preview.facebookCta")}
        </div>
        <div className="text-center text-[11px] text-[#65676b]">
          {host(listing.link)}
        </div>
        <div className="border-t border-[#e4e6eb] pt-2">
          <div className="text-sm font-semibold">
            {t("social.preview.description")}
          </div>
          <p className="line-clamp-6 whitespace-pre-line text-sm text-[#1c1e21]">
            {listing.description}
          </p>
        </div>
      </div>
    </Phone>
  );
}

function WhatsAppCatalog({ listing }: { listing: Listing }) {
  const { t } = useTranslation();
  const shopName = useShop().current?.name ?? "";
  const price = usePrice(listing);
  return (
    <Phone>
      <div className="flex items-center gap-2 bg-[#008069] px-3 py-2.5 text-white">
        <ChevronLeft className="size-5" aria-hidden />
        <span className="truncate text-sm font-semibold">{shopName}</span>
      </div>
      <Photos images={listing.images} alt={listing.title} />
      <div className="flex flex-col gap-1 p-3">
        <div className="text-base font-medium leading-snug">
          {listing.title}
        </div>
        <div className="text-[15px] font-semibold">{price}</div>
        <p className="line-clamp-4 whitespace-pre-line text-sm text-[#54656f]">
          {listing.description}
        </p>
        <div className="mt-1 truncate text-sm text-[#027eb5]">
          {listing.link}
        </div>
      </div>
      <div className="flex flex-col gap-2 border-t border-[#e9edef] p-3">
        <div className="flex items-center justify-center gap-2 rounded-full border border-[#008069] py-2 text-sm font-medium text-[#008069]">
          <MessageCircle className="size-4" aria-hidden />
          {t("social.preview.whatsappMessage")}
        </div>
        <div className="flex items-center justify-center gap-2 rounded-full bg-[#008069] py-2 text-sm font-medium text-white">
          <ShoppingBag className="size-4" aria-hidden />
          {t("social.preview.whatsappCart")}
        </div>
      </div>
    </Phone>
  );
}

function TikTokShop({ listing }: { listing: Listing }) {
  const { t } = useTranslation();
  const shopName = useShop().current?.name ?? "";
  const price = usePrice(listing);
  return (
    <Phone dark>
      <Photos images={listing.images} alt={listing.title} />
      <div className="flex flex-col gap-2 p-3">
        <div className="text-xl font-bold text-[#fe2c55]">{price}</div>
        <div className="line-clamp-2 text-sm font-medium leading-snug">
          {listing.title}
        </div>
        <div className="flex items-center gap-2 rounded-md bg-white/10 px-2 py-1.5 text-xs">
          <Store className="size-4" aria-hidden />
          <span className="truncate">{shopName}</span>
        </div>
        <p className="line-clamp-3 whitespace-pre-line text-xs text-white/70">
          {listing.description}
        </p>
      </div>
      <div className="flex items-center gap-2 border-t border-white/10 p-3">
        <Share2 className="size-5 text-white/70" aria-hidden />
        <Heart className="size-5 text-white/70" aria-hidden />
        <div className="ml-auto rounded-md bg-[#fe2c55] px-5 py-2 text-sm font-semibold">
          {t("social.preview.tiktokBuy")}
        </div>
      </div>
    </Phone>
  );
}

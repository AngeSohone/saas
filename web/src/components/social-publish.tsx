import {
  type Campaign,
  type ChannelState,
  formatMoney,
  type SocialChannel,
  type Product,
  type Supply,
} from "@gnango/api-client";
import {
  Check,
  Copy,
  ExternalLink,
  Eye,
  ImageOff,
  Megaphone,
  RefreshCw,
  Send,
} from "lucide-react";
import { Link } from "@tanstack/react-router";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { SocialPreview } from "@/components/social-preview";
import { WhatsAppNews } from "@/components/whatsapp-news";
import { WhatsAppGroupShare } from "@/components/whatsapp-group-share";
import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  CardTitle,
  ErrorBanner,
  Spinner,
} from "@/components/ui";
import { locale } from "@/i18n";
import {
  behindProduct,
  type CampaignSource,
  useCampaign,
  usePrepareCampaign,
  usePublishCampaign,
  useShopChannels,
} from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";
import { useShop } from "@/shop";

const CHANNELS: SocialChannel[] = ["facebook", "whatsapp", "tiktok"];
const PUBLISHABLE_STATUSES = ["partially_received", "received"];

/** Why a channel cannot be chosen, or null when it can. */
function blocker(
  state: ChannelState | undefined,
): "notIncluded" | "notLinked" | "unavailable" | null {
  if (!state?.included) return "notIncluded";
  if (!state.linked) return "notLinked";
  if (!state.available) return "unavailable";
  return null;
}

/** Supply page: the received products as product posts on Facebook Shop, WhatsApp Business and TikTok Shop,
 * each with its Gnango payment link. Prepared automatically; published when the owner taps "Publier". */
export function SocialPublishCard({ supply }: { supply: Supply }) {
  const visible = PUBLISHABLE_STATUSES.includes(supply.status);
  if (!visible) return null;
  return <SocialCard source={{ kind: "supply", supply }} />;
}

/** Product page: this product's own post on the social channels, whatever supply it came from. */
export function ProductSocialCard({ product }: { product: Product }) {
  if (!product.active) return null;
  return (
    <SocialCard
      source={{
        kind: "product",
        productId: product.id,
        productVersion: product.version,
      }}
    />
  );
}

/** Products page: the whole catalogue as one post on the social channels (new products join it). */
export function CatalogSocialCard() {
  return <SocialCard source={{ kind: "catalog" }} />;
}

function SocialCard({ source }: { source: CampaignSource }) {
  const { t } = useTranslation();
  const shop = useShop();
  const campaign = useCampaign(source, true);
  const channels = useShopChannels(true);
  const owner = shop.can("marketing.campaigns.publish");
  const prepare = usePrepareCampaign(source);
  const forProduct = source.kind === "product";
  const forCatalog = source.kind === "catalog";
  const own = forProduct || forCatalog;
  const kind = forCatalog ? "catalog" : forProduct ? "product" : "";
  const text = (key: string) =>
    t(`social.${kind ? kind + key[0]?.toUpperCase() + key.slice(1) : key}`);

  return (
    <Card className={own ? "mb-6" : "mt-6"}>
      <div className="mb-4 flex items-start gap-3">
        <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-brand-soft text-brand-text">
          <Megaphone className="size-5" aria-hidden />
        </div>
        <div>
          <CardTitle>{t("social.title")}</CardTitle>
          <p className="text-sm text-muted">
            {text("subtitle")}
          </p>
        </div>
      </div>
      {source.kind === "product" &&
        behindProduct(campaign.data, source.productVersion) && (
          <p
            role="status"
            className="mb-3 flex items-center gap-2 text-sm text-muted"
          >
            <RefreshCw className="size-4 animate-spin" aria-hidden />
            {t("social.preview.updating")}
          </p>
        )}
      <ErrorBanner
        error={campaign.error ?? channels.error}
        onRetry={() => void campaign.refetch()}
      />
      {campaign.isLoading ? (
        <Spinner />
      ) : campaign.data ? (
        <CampaignView
          campaign={campaign.data}
          channels={channels.data ?? []}
          owner={owner}
        />
      ) : owner ? (
        <div className="flex flex-col items-start gap-3">
          <p className="text-sm text-muted">
            {text("notPrepared")}
          </p>
          <ErrorBanner error={prepare.error} />
          <Button loading={prepare.isPending} onClick={() => prepare.mutate()}>
            {t(forCatalog ? "social.prepareCatalog" : forProduct ? "social.prepareProduct" : "social.prepare")}
          </Button>
        </div>
      ) : (
        <p className="text-sm text-muted">{t("social.ownerOnly")}</p>
      )}
    </Card>
  );
}

function CampaignView({
  campaign,
  channels,
  owner,
}: {
  campaign: Campaign;
  channels: ChannelState[];
  owner: boolean;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const publish = usePublishCampaign(campaign);
  const states = new Map(channels.map((c) => [c.channel, c]));
  const publishable = campaign.items.filter((i) => i.problems.length === 0);
  const [previewing, setPreviewing] = useState<string | null>(null);
  const previewItem = campaign.items.find((i) => i.variant_id === previewing);
  const previewListing = previewing ? campaign.listings[previewing] : undefined;
  // one click: every network the shop can publish on, or just one
  const usable = CHANNELS.filter((c) => !blocker(states.get(c)));
  const publishTo = (targets: SocialChannel[]) =>
    publish.mutate(targets, {
      onSuccess: () =>
        toast(
          t("social.published"),
          "success",
          targets.some((c) => states.get(c)?.sandbox)
            ? t("social.sandboxBody")
            : undefined,
        ),
    });
  const publishingOne = publish.isPending && publish.variables?.length === 1;

  return (
    <div className="flex flex-col gap-5">
      <ul className="divide-y divide-line rounded-lg border border-line">
        {campaign.items.map((item) => {
          const link = campaign.links[item.variant_id];
          return (
            <li key={item.variant_id} className="flex items-center gap-3 p-3">
              {item.image ? (
                <img
                  src={item.image}
                  alt=""
                  className="size-12 shrink-0 rounded-md border border-line object-cover"
                />
              ) : (
                <div className="flex size-12 shrink-0 items-center justify-center rounded-md bg-canvas text-muted">
                  <ImageOff className="size-5" aria-hidden />
                </div>
              )}
              <div className="min-w-0 flex-1">
                {item.product_id && !campaign.product_id ? (
                  <Link
                    to="/products/$productId"
                    params={{ productId: item.product_id }}
                    className="block truncate font-medium hover:underline"
                  >
                    {item.title}
                  </Link>
                ) : (
                  <div className="truncate font-medium">{item.title}</div>
                )}
                <div className="text-sm text-muted">
                  {[
                    item.quantity != null &&
                      t("social.quantity", { count: item.quantity }),
                    item.price && formatMoney(item.price, locale()),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </div>
                {item.problems.length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-1">
                    {item.problems.map((p) => (
                      <Badge key={p} tone="warning">
                        {t(`social.problems.${p}`)}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
              {campaign.listings[item.variant_id] && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setPreviewing(item.variant_id)}
                >
                  <Eye className="size-4" aria-hidden />
                  {t("social.preview.open")}
                </Button>
              )}
              {link && item.problems.length === 0 && (
                <PaymentLink link={link} />
              )}
            </li>
          );
        })}
      </ul>

      <section aria-labelledby="social-channels">
        <h3 id="social-channels" className="mb-2 text-sm font-medium">
          {t("social.channels")}
        </h3>
        <div className="grid gap-2 sm:grid-cols-3">
          {CHANNELS.map((c) => {
            const state = states.get(c);
            const why = blocker(state);
            const last = [...campaign.publications]
              .reverse()
              .find((p) => p.channel === c);
            return (
              <div
                key={c}
                className={`flex flex-col gap-2 rounded-lg border p-3 text-sm ${
                  why ? "border-line bg-canvas text-muted" : "border-line"
                }`}
              >
                <span className="flex items-center gap-2 font-medium text-ink">
                  {t(`social.channel.${c}`)}
                  {state?.sandbox && !why && (
                    <Badge tone="warning">{t("social.sandbox")}</Badge>
                  )}
                </span>
                {why && <span>{t(`social.blocked.${why}`)}</span>}
                {why === "notLinked" && owner && (
                  <Link
                    to="/settings"
                    className="text-brand-dark hover:underline"
                  >
                    {t("social.linkAccount")}
                  </Link>
                )}
                {last && (
                  <span
                    className={
                      Object.keys(last.failed).length
                        ? "text-warning"
                        : "text-brand-dark"
                    }
                  >
                    <Check className="mr-1 inline size-3.5" aria-hidden />
                    {t("social.lastPublished", {
                      date: formatDateTime(last.published_at, locale()),
                      count: last.published,
                    })}
                    {Object.keys(last.failed).length > 0 &&
                      ` · ${t("social.failed", { count: Object.keys(last.failed).length })}`}
                  </span>
                )}
                {c === "whatsapp" && <WhatsAppGroupShare campaign={campaign} />}
                {c === "whatsapp" && <WhatsAppNews campaign={campaign} />}
                {owner && !why && (
                  <Button
                    size="sm"
                    variant="secondary"
                    className="mt-auto"
                    disabled={!publishable.length || publish.isPending}
                    loading={publishingOne && publish.variables?.[0] === c}
                    onClick={() => publishTo([c])}
                  >
                    <Send className="size-4" aria-hidden />
                    {t("social.publishOne", {
                      network: t(`social.channel.${c}`),
                    })}
                  </Button>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {publishable.length < campaign.items.length && (
        <p className="text-sm text-muted">
          {campaign.product_id
            ? t("social.productFixProblems")
            : t("social.fixProblems", {
                count: campaign.items.length - publishable.length,
              })}
        </p>
      )}
      {previewItem && previewListing && (
        <SocialPreview
          listing={previewListing}
          problems={previewItem.problems}
          channels={channels}
          open
          onClose={() => setPreviewing(null)}
        />
      )}
      <ErrorBanner error={publish.error} />
      {owner ? (
        <div className="flex flex-wrap items-center gap-3">
          <Button
            disabled={
              !usable.length || !publishable.length || publish.isPending
            }
            loading={publish.isPending && !publishingOne}
            onClick={() => publishTo(usable)}
          >
            <Send className="size-4" aria-hidden />
            {t("social.publishAll", {
              count: publishable.length,
              networks: usable.length,
            })}
          </Button>
          <span className="text-sm text-muted">{t("social.paymentHint")}</span>
        </div>
      ) : (
        <p className="text-sm text-muted">{t("social.ownerOnly")}</p>
      )}
    </div>
  );
}

function PaymentLink({ link }: { link: string }) {
  const { t } = useTranslation();
  const toast = useToast();
  return (
    <div className="flex shrink-0 gap-1">
      <Button
        size="sm"
        variant="ghost"
        aria-label={t("social.copyLink")}
        title={t("social.copyLink")}
        onClick={() =>
          void navigator.clipboard
            .writeText(link)
            .then(() => toast(t("social.linkCopied")))
        }
      >
        <Copy className="size-4" aria-hidden />
      </Button>
      <a
        href={link}
        target="_blank"
        rel="noreferrer"
        aria-label={t("social.openLink")}
        title={t("social.openLink")}
        className="inline-flex h-9 items-center rounded-md px-2 text-brand-dark hover:bg-canvas"
      >
        <ExternalLink className="size-4" aria-hidden />
      </a>
    </div>
  );
}

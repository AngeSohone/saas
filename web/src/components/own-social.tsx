import type { ShopChannels, SocialChannel } from "@gnango/api-client";
import { Globe, Link2Off, Music2, Share2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { locale } from "@/i18n";
import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  CardTitle,
  ErrorBanner,
  Spinner,
} from "@/components/ui";
import {
  useOwnSocialAccounts,
  useStartSocialLogin,
  useUnlinkChannel,
} from "@/lib/queries";
import { useShop } from "@/shop";

/** Each network's sign-in covers the channels its accounts can feed. */
const NETWORKS = [
  { provider: "meta", channels: ["facebook", "whatsapp"], icon: Globe },
  { provider: "tiktok", channels: ["tiktok"], icon: Music2 },
] as const;

const ID_OF = {
  facebook: "facebook_catalog_id",
  whatsapp: "whatsapp_catalog_id",
  tiktok: "tiktok_shop_id",
} as const;

/**
 * Boutique page (owners): link the shop's Facebook / WhatsApp catalogue and TikTok shop by signing in to the
 * network, which proves the account is theirs. Nothing is typed, and no token is kept.
 */
export function OwnSocialAccountsCard() {
  const { t } = useTranslation();
  const allowed = useShop().can("marketing.channels.manage");
  const accounts = useOwnSocialAccounts(allowed);
  if (!allowed) return null;
  return (
    <Card className="mb-6 max-w-xl">
      <CardTitle>
        <span className="flex items-center gap-2">
          <Share2 className="size-5 text-brand-text" aria-hidden />
          {t("socialAccounts.title")}
        </span>
      </CardTitle>
      <ErrorBanner
        error={accounts.error}
        onRetry={() => void accounts.refetch()}
      />
      {accounts.isLoading ? (
        <Spinner />
      ) : (
        accounts.data && <Networks saved={accounts.data} />
      )}
    </Card>
  );
}

function Networks({ saved }: { saved: ShopChannels }) {
  const { t } = useTranslation();
  const toast = useToast();
  const start = useStartSocialLogin();
  const unlink = useUnlinkChannel();
  const states = new Map(saved.channels.map((c) => [c.channel, c]));
  const verified = new Set<string>(saved.verified_channels);

  return (
    <div className="flex flex-col gap-5">
      <p className="text-sm text-muted">{t("socialAccounts.hint")}</p>
      <ErrorBanner error={start.error ?? unlink.error} />
      {NETWORKS.map(({ provider, channels, icon: Icon }) => {
        const linked = channels.filter((c) => saved[ID_OF[c]]);
        return (
          <section
            key={provider}
            className="flex flex-col gap-3 rounded-md border border-line p-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="flex items-center gap-2 font-medium">
                <Icon className="size-4" aria-hidden />
                {t(`socialAccounts.network.${provider}`)}
              </h3>
              <Button
                variant={linked.length ? "secondary" : "primary"}
                loading={start.isPending && start.variables === provider}
                onClick={() =>
                  start.mutate(provider, {
                    // the network (or the dev sandbox) brings the owner back to /connect/callback
                    onSuccess: (r) => window.location.assign(r.authorize_url),
                  })
                }
              >
                {t(
                  linked.length
                    ? "socialAccounts.change"
                    : `socialAccounts.connect.${provider}`,
                )}
              </Button>
            </div>
            <ul className="flex flex-col gap-2 text-sm">
              {channels.map((channel) => (
                <ChannelRow
                  key={channel}
                  channel={channel}
                  id={saved[ID_OF[channel]]}
                  proved={verified.has(channel)}
                  included={states.get(channel)?.included ?? false}
                  busy={unlink.isPending}
                  onUnlink={() =>
                    unlink.mutate(
                      { version: saved.version, channel },
                      {
                        onSuccess: () =>
                          toast(t("socialAccounts.unlinked"), "success"),
                      },
                    )
                  }
                />
              ))}
            </ul>
            {provider === "meta" && linked.length > 0 && (
              <MetaConnection saved={saved} />
            )}
          </section>
        );
      })}
    </div>
  );
}

/** Whether Gnango can publish for this shop: the shop's own token from the sign-in, and when it ends. */
function MetaConnection({ saved }: { saved: ShopChannels }) {
  const { t } = useTranslation();
  if (!saved.meta_token_set)
    return (
      <Badge tone="warning">{t("socialAccounts.connection.missing")}</Badge>
    );
  const ends = saved.meta_token_expires_at
    ? new Date(saved.meta_token_expires_at)
    : null;
  if (!ends)
    return (
      <p className="text-sm text-muted">
        {t("socialAccounts.connection.support")}
      </p>
    );
  if (ends.getTime() <= Date.now())
    return (
      <Badge tone="warning">{t("socialAccounts.connection.expired")}</Badge>
    );
  return (
    <p className="text-sm text-muted">
      {t("socialAccounts.connection.active", {
        date: ends.toLocaleDateString(locale()),
      })}
    </p>
  );
}

function ChannelRow({
  channel,
  id,
  proved,
  included,
  busy,
  onUnlink,
}: {
  channel: SocialChannel;
  id: string | null | undefined;
  proved: boolean;
  included: boolean;
  busy: boolean;
  onUnlink: () => void;
}) {
  const { t } = useTranslation();
  return (
    <li className="flex flex-wrap items-center justify-between gap-2">
      <span className="flex flex-wrap items-center gap-2">
        <span className="text-muted">{t(`social.channel.${channel}`)}</span>
        {id ? (
          <>
            <span className="font-medium tabular-nums">{id}</span>
            <Badge tone={proved ? "brand" : "neutral"}>
              {t(proved ? "socialAccounts.proved" : "socialAccounts.bySupport")}
            </Badge>
          </>
        ) : (
          <span className="text-muted">{t("socialAccounts.notLinked")}</span>
        )}
        {!included && (
          <Badge tone="warning">{t("admin.social.notIncluded")}</Badge>
        )}
      </span>
      {id && (
        <Button
          size="sm"
          variant="ghost"
          disabled={busy}
          aria-label={t("socialAccounts.unlink", {
            channel: t(`social.channel.${channel}`),
          })}
          onClick={onUnlink}
        >
          <Link2Off className="size-4" aria-hidden />
        </Button>
      )}
    </li>
  );
}

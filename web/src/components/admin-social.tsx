import type { ShopChannels } from "@gnango/api-client";
import { Share2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  CardTitle,
  ErrorBanner,
  Field,
  Input,
  Spinner,
} from "@/components/ui";
import { useAdminShopChannels, useLinkShopChannels } from "@/lib/queries";

const FIELDS = [
  ["facebook_catalog_id", "facebook"],
  ["whatsapp_catalog_id", "whatsapp"],
  ["tiktok_shop_id", "tiktok"],
] as const;

const PROFILE_NETWORKS = [
  "instagram",
  "facebook_page",
  "tiktok",
  "youtube",
  "x",
  "linkedin",
  "snapchat",
  "pinterest",
  "telegram",
] as const;

/** Admin (support): the shop's Meta catalogues and TikTok Shop; Gnango's platform credentials publish to them. */
export function SocialChannelsCard({ shopId }: { shopId: string }) {
  const { t } = useTranslation();
  const channels = useAdminShopChannels(shopId);
  return (
    <Card>
      <CardTitle>
        <span className="flex items-center gap-2">
          <Share2 className="size-5 text-brand-text" aria-hidden />
          {t("admin.social.title")}
        </span>
      </CardTitle>
      <ErrorBanner
        error={channels.error}
        onRetry={() => void channels.refetch()}
      />
      {channels.isLoading ? (
        <Spinner />
      ) : (
        channels.data && (
          <ChannelsForm
            key={channels.data.version}
            shopId={shopId}
            saved={channels.data}
          />
        )
      )}
    </Card>
  );
}

function ChannelsForm({
  shopId,
  saved,
}: {
  shopId: string;
  saved: ShopChannels;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const link = useLinkShopChannels(shopId);
  const [values, setValues] = useState(() => ({
    facebook_catalog_id: saved.facebook_catalog_id ?? "",
    whatsapp_catalog_id: saved.whatsapp_catalog_id ?? "",
    tiktok_shop_id: saved.tiktok_shop_id ?? "",
    whatsapp_channel_id: saved.whatsapp_channel_id ?? "",
  }));
  // the shop's Meta token: write-only. Empty keeps the stored one; "remove" clears it
  const [token, setToken] = useState("");
  const [removeToken, setRemoveToken] = useState(false);
  const [profiles, setProfiles] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      PROFILE_NETWORKS.map((n) => [n, saved.social_profiles?.[n] ?? ""]),
    ),
  );
  const states = new Map(saved.channels.map((c) => [c.channel, c]));

  function submit(e: FormEvent) {
    e.preventDefault();
    link.mutate(
      {
        ...values,
        social_profiles: profiles,
        ...(removeToken
          ? { meta_access_token: "" }
          : token.trim()
            ? { meta_access_token: token.trim() }
            : {}),
      },
      {
        onSuccess: () => toast(t("admin.social.saved"), "success"),
      },
    );
  }

  return (
    <form className="flex flex-col gap-4" onSubmit={submit}>
      <p className="text-sm text-muted">{t("admin.social.hint")}</p>
      <ErrorBanner error={link.error} />
      {FIELDS.map(([name, channel]) => {
        const state = states.get(channel);
        return (
          <Field
            key={name}
            label={t(`social.channel.${channel}`)}
            hint={t(`admin.social.hints.${channel}`)}
            optional
          >
            {(p) => (
              <div className="flex flex-col gap-1.5">
                <Input
                  {...p}
                  inputMode={channel === "tiktok" ? "text" : "numeric"}
                  autoComplete="off"
                  maxLength={64}
                  value={values[name]}
                  onChange={(e) =>
                    setValues((v) => ({ ...v, [name]: e.target.value }))
                  }
                />
                <span className="flex flex-wrap gap-1">
                  <Badge tone={state?.included ? "brand" : "neutral"}>
                    {t(
                      state?.included
                        ? "admin.social.included"
                        : "admin.social.notIncluded",
                    )}
                  </Badge>
                  {!state?.available && (
                    <Badge tone="warning">
                      {t("social.blocked.unavailable")}
                    </Badge>
                  )}
                  {state?.sandbox && (
                    <Badge tone="warning">{t("social.sandbox")}</Badge>
                  )}
                </span>
              </div>
            )}
          </Field>
        );
      })}
      <Field
        label={t("admin.social.token")}
        hint={t("admin.social.hints.token")}
        optional
      >
        {(p) => (
          <div className="flex flex-col gap-1.5">
            <Input
              {...p}
              type="password"
              autoComplete="new-password"
              maxLength={600}
              placeholder={
                saved.meta_token_set
                  ? `${t("admin.social.tokenSet")} ${saved.meta_token_hint ?? ""}`
                  : ""
              }
              value={token}
              onChange={(e) => setToken(e.target.value)}
              disabled={removeToken}
            />
            {saved.meta_token_set && (
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={removeToken}
                  onChange={(e) => setRemoveToken(e.target.checked)}
                />
                {t("admin.social.tokenRemove")}
              </label>
            )}
          </div>
        )}
      </Field>
      <Field
        label={t("admin.social.channel")}
        hint={t("admin.social.hints.channel")}
        optional
      >
        {(p) => (
          <Input
            {...p}
            autoComplete="off"
            maxLength={100}
            value={values.whatsapp_channel_id}
            onChange={(e) =>
              setValues((v) => ({ ...v, whatsapp_channel_id: e.target.value }))
            }
          />
        )}
      </Field>
      <fieldset className="flex flex-col gap-3 rounded-md border border-line p-3">
        <legend className="px-1 text-sm font-medium">
          {t("admin.social.profiles")}
        </legend>
        <p className="text-sm text-muted">{t("admin.social.profilesHint")}</p>
        {PROFILE_NETWORKS.map((n) => (
          <Field key={n} label={t(`admin.social.profile.${n}`)} optional>
            {(p) => (
              <Input
                {...p}
                autoComplete="off"
                maxLength={200}
                placeholder="@boutique"
                value={profiles[n] ?? ""}
                onChange={(e) =>
                  setProfiles((v) => ({ ...v, [n]: e.target.value }))
                }
              />
            )}
          </Field>
        ))}
      </fieldset>
      <Button type="submit" loading={link.isPending} className="self-start">
        {t("common.save")}
      </Button>
    </form>
  );
}

import { Link } from "@tanstack/react-router";
import { Check, Minus } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Badge, Button, Card, Spinner } from "@/components/ui";
import { useOwnSocialAccounts, useSocialSpace } from "@/lib/queries";

type Support = "yes" | "no";
interface Row {
  network: "facebook" | "instagram" | "whatsapp" | "tiktok";
  connected: boolean;
  features: { key: string; support: Support }[];
  action?: { to: string; label: string };
}

/**
 * What each network lets Gnango do for the shop, and only that: a capability is listed as available when the
 * network's own API allows it, and as unavailable (with the reason) when it does not.
 */
export function NetworksOverview() {
  const { t } = useTranslation();
  const space = useSocialSpace();
  const accounts = useOwnSocialAccounts();
  if (space.isLoading || accounts.isLoading) return <Spinner />;
  const connected = space.data?.connected ?? [];
  const a = accounts.data;
  const yes = (...keys: string[]) => keys.map((key) => ({ key, support: "yes" as const }));
  const no = (...keys: string[]) => keys.map((key) => ({ key, support: "no" as const }));
  const rows: Row[] = [
    {
      network: "facebook",
      connected: connected.includes("facebook"),
      features: yes("post", "schedule", "comments", "reply"),
    },
    {
      network: "instagram",
      connected: connected.includes("instagram"),
      features: yes("post", "schedule", "comments", "reply"),
    },
    {
      network: "whatsapp",
      connected: !!a?.whatsapp_catalog_id || !!a?.whatsapp_group_link,
      features: [...yes("share", "catalogue"), ...no("post", "comments")],
      action: { to: "/products", label: t("social.space.networks.openProducts") },
    },
    {
      network: "tiktok",
      connected: !!a?.tiktok_shop_id,
      features: [...yes("catalogue"), ...no("post", "comments")],
      action: { to: "/products", label: t("social.space.networks.openProducts") },
    },
  ];
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {rows.map((r) => (
        <Card key={r.network} className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-semibold">{t(`social.space.network.${r.network}`)}</h3>
            <Badge tone={r.connected ? "brand" : "neutral"}>
              {t(r.connected ? "social.space.networks.linked" : "social.space.networks.notLinked")}
            </Badge>
          </div>
          <ul className="flex flex-col gap-2 text-sm">
            {r.features.map((f) => (
              <li key={f.key} className="flex items-start gap-2">
                {f.support === "yes" ? (
                  <Check className="mt-0.5 size-4 shrink-0 text-brand-text" aria-label={t("social.space.networks.available")} />
                ) : (
                  <Minus className="mt-0.5 size-4 shrink-0 text-muted" aria-label={t("social.space.networks.unavailable")} />
                )}
                <span className={f.support === "no" ? "text-muted" : undefined}>
                  {t(`social.space.networks.${r.network}.${f.key}.${f.support}`)}
                </span>
              </li>
            ))}
          </ul>
          {r.action && (
            <div className="mt-auto">
              <Link to={r.action.to}>
                <Button size="sm" variant="secondary">
                  {r.action.label}
                </Button>
              </Link>
            </div>
          )}
        </Card>
      ))}
    </div>
  );
}

/** Where the text of a post can still go by hand (the networks that give no API to post for the owner). */
export function ShareElsewhere({ text, link }: { text: string; link: string }) {
  const { t } = useTranslation();
  const caption = [text.trim(), link.trim()].filter(Boolean).join("\n\n");
  if (!caption) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border border-line p-3 text-sm">
      <span className="text-muted">{t("social.space.networks.shareHint")}</span>
      <a
        href={`https://wa.me/?text=${encodeURIComponent(caption)}`}
        target="_blank"
        rel="noreferrer"
        className="inline-flex h-8 items-center rounded-full bg-brand-soft px-4 text-xs font-medium hover:shadow-md"
      >
        {t("social.space.networks.whatsapp.send")}
      </a>
      <button
        type="button"
        onClick={() => void navigator.clipboard?.writeText(caption)}
        className="inline-flex h-8 items-center rounded-full border border-line px-4 text-xs font-medium hover:bg-brand-soft"
      >
        {t("social.space.networks.copy")}
      </button>
    </div>
  );
}

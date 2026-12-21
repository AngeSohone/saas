import type { SocialPost } from "@gnango/api-client";
import {
  ExternalLink,
  Globe,
  Camera,
  Pencil,
  Plus,
  Trash2,
  Unplug,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { NetworksOverview } from "@/components/social-networks";
import { CommentsInbox } from "@/components/social-comments";
import { SocialComposer } from "@/components/social-composer";
import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  PageHeader,
  Spinner,
} from "@/components/ui";
import { locale } from "@/i18n";
import {
  useDeletePost,
  useDisconnectPage,
  useSocialComments,
  useSocialPosts,
  useSocialSpace,
  useStartSocialLogin,
} from "@/lib/queries";
import { cn, formatDateTime } from "@/lib/utils";

const TONE = {
  draft: "neutral",
  scheduled: "warning",
  published: "brand",
  partial: "warning",
  failed: "danger",
} as const;

/** "Réseaux sociaux": the owner's own Page and Instagram account: write posts, schedule them, answer comments. */
export function SocialPage() {
  const { t } = useTranslation();
  const space = useSocialSpace();
  const [tab, setTab] = useState<"posts" | "comments" | "networks">("posts");
  const [composing, setComposing] = useState<SocialPost | "new" | null>(null);
  const connected = space.data?.connected ?? [];
  const comments = useSocialComments(connected.length > 0);
  const todo = (comments.data ?? []).filter((c) => !c.replied).length;

  return (
    <>
      <PageHeader
        title={t("social.space.title")}
        subtitle={t("social.space.subtitle")}
        actions={
          connected.length > 0 && !composing ? (
            <Button onClick={() => setComposing("new")}>
              <Plus className="size-4" aria-hidden />
              {t("social.space.new")}
            </Button>
          ) : undefined
        }
      />
      <ErrorBanner error={space.error} onRetry={() => void space.refetch()} />
      {space.isLoading ? (
        <Spinner />
      ) : !connected.length ? (
        <ConnectPage />
      ) : (
        <div className="flex flex-col gap-6">
          <Connected
            page={space.data?.page_name ?? ""}
            instagram={space.data?.instagram_name ?? null}
          />
          {composing ? (
            <SocialComposer
              connected={connected}
              editing={composing === "new" ? undefined : composing}
              onDone={() => setComposing(null)}
            />
          ) : (
            <>
              <div
                role="tablist"
                aria-label={t("social.space.title")}
                className="flex gap-1 border-b border-line"
              >
                {(["posts", "comments", "networks"] as const).map((k) => (
                  <button
                    key={k}
                    role="tab"
                    type="button"
                    aria-selected={tab === k}
                    onClick={() => setTab(k)}
                    className={cn(
                      "-mb-px border-b-2 px-4 py-2 text-sm font-medium focus-visible:outline-2",
                      tab === k
                        ? "border-brand text-ink"
                        : "border-transparent text-muted hover:text-ink",
                    )}
                  >
                    {t(`social.space.tab_${k}`)}
                    {k === "comments" && todo > 0 && (
                      <span className="ml-2 rounded-full bg-brand px-2 py-0.5 text-xs text-ink">
                        {todo}
                      </span>
                    )}
                  </button>
                ))}
              </div>
              {tab === "posts" ? (
                <Posts onEdit={setComposing} onNew={() => setComposing("new")} />
              ) : tab === "comments" ? (
                <CommentsInbox />
              ) : (
                <NetworksOverview />
              )}
            </>
          )}
        </div>
      )}
    </>
  );
}

function ConnectPage() {
  const { t } = useTranslation();
  const start = useStartSocialLogin();
  return (
    <Card className="mx-auto flex max-w-xl flex-col gap-4">
      <h2 className="text-lg font-semibold">{t("social.space.connectTitle")}</h2>
      <ul className="flex list-disc flex-col gap-1 pl-5 text-sm text-muted">
        <li>{t("social.space.benefit1")}</li>
        <li>{t("social.space.benefit2")}</li>
        <li>{t("social.space.benefit3")}</li>
      </ul>
      <p className="text-xs text-muted">{t("social.space.connectNote")}</p>
      <ErrorBanner error={start.error} />
      <div>
        <Button
          loading={start.isPending}
          onClick={() =>
            start.mutate("meta_pages", {
              onSuccess: (r) => window.location.assign(r.authorize_url),
            })
          }
        >
          <Globe className="size-4" aria-hidden />
          {t("social.space.connect")}
        </Button>
      </div>
    </Card>
  );
}

function Connected({ page, instagram }: { page: string; instagram: string | null }) {
  const { t } = useTranslation();
  const toast = useToast();
  const start = useStartSocialLogin();
  const off = useDisconnectPage();
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-line bg-surface px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="inline-flex items-center gap-2 font-medium">
          <Globe className="size-4 text-brand-text" aria-hidden />
          {page}
        </span>
        {instagram ? (
          <span className="inline-flex items-center gap-2 text-muted">
            <Camera className="size-4" aria-hidden />@{instagram}
          </span>
        ) : (
          <span className="text-xs text-muted">{t("social.space.noInstagram")}</span>
        )}
      </div>
      <div className="flex gap-2">
        <Button
          size="sm"
          variant="ghost"
          loading={start.isPending}
          onClick={() =>
            start.mutate("meta_pages", {
              onSuccess: (r) => window.location.assign(r.authorize_url),
            })
          }
        >
          {t("social.space.change")}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          loading={off.isPending}
          onClick={() => {
            if (window.confirm(t("social.space.disconnectConfirm")))
              off.mutate(undefined, {
                onSuccess: () => toast(t("social.space.disconnected"), "success"),
              });
          }}
        >
          <Unplug className="size-4" aria-hidden />
          {t("social.space.disconnect")}
        </Button>
      </div>
    </div>
  );
}

function Posts({
  onEdit,
  onNew,
}: {
  onEdit: (p: SocialPost) => void;
  onNew: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const posts = useSocialPosts();
  const del = useDeletePost();
  if (posts.isLoading) return <Spinner />;
  const items = posts.data ?? [];
  return (
    <div className="flex flex-col gap-3">
      <ErrorBanner error={posts.error ?? del.error} onRetry={() => void posts.refetch()} />
      {items.length === 0 ? (
        <EmptyState
          action={
            <Button onClick={onNew}>
              <Plus className="size-4" aria-hidden />
              {t("social.space.new")}
            </Button>
          }
        >
          {t("social.space.noPosts")}
        </EmptyState>
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((p) => {
            const editable = ["draft", "scheduled", "failed"].includes(p.status);
            return (
              <li key={p.id}>
                <Card className="flex gap-4">
                  {p.images[0] && (
                    <img
                      src={p.images[0]}
                      alt=""
                      className="size-20 shrink-0 rounded-md border border-line object-cover"
                    />
                  )}
                  <div className="flex min-w-0 flex-1 flex-col gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={TONE[p.status as keyof typeof TONE] ?? "neutral"}>
                        {t(`social.space.status.${p.status}`)}
                      </Badge>
                      <span className="text-xs text-muted">
                        {p.networks.map((n) => t(`social.space.network.${n}`)).join(" + ")}
                        {" · "}
                        {p.status === "scheduled" && p.scheduled_at
                          ? formatDateTime(p.scheduled_at, locale())
                          : formatDateTime(p.published_at ?? p.created_at, locale())}
                      </span>
                    </div>
                    <p className="line-clamp-2 whitespace-pre-line break-words text-sm">
                      {p.text || t("social.space.photoOnly")}
                    </p>
                    {p.results
                      .filter((r) => r.error)
                      .map((r) => (
                        <p key={r.network} className="text-sm text-danger" role="alert">
                          {t(`social.space.network.${r.network}`)} : {r.error}
                        </p>
                      ))}
                    <div className="flex flex-wrap items-center gap-2">
                      {editable && (
                        <>
                          <Button size="sm" variant="secondary" onClick={() => onEdit(p)}>
                            <Pencil className="size-4" aria-hidden />
                            {t(p.status === "failed" ? "social.space.retry" : "social.space.editPost")}
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            loading={del.isPending && del.variables === p.id}
                            onClick={() => {
                              if (window.confirm(t("social.space.deleteConfirm")))
                                del.mutate(p.id, {
                                  onSuccess: () => toast(t("social.space.deleted"), "success"),
                                });
                            }}
                          >
                            <Trash2 className="size-4" aria-hidden />
                            {t("common.delete")}
                          </Button>
                        </>
                      )}
                      {p.results
                        .filter((r) => r.url)
                        .map((r) => (
                          <a
                            key={r.network}
                            href={r.url ?? undefined}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 text-sm text-brand-text underline"
                          >
                            <ExternalLink className="size-3.5" aria-hidden />
                            {t(`social.space.network.${r.network}`)}
                          </a>
                        ))}
                    </div>
                  </div>
                </Card>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

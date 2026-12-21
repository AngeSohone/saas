import type { SocialComment } from "@gnango/api-client";
import { Check, CornerDownRight, MessageCircle } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Spinner,
  Textarea,
} from "@/components/ui";
import { locale } from "@/i18n";
import { useReplyToComment, useSocialComments } from "@/lib/queries";
import { cn, formatDateTime } from "@/lib/utils";

const QUICK = ["thanks", "available", "dm", "price"] as const;

/** The inbox: the latest comments under the owner's posts, the ones waiting for an answer first. */
export function CommentsInbox() {
  const { t } = useTranslation();
  const comments = useSocialComments();
  const [filter, setFilter] = useState<"todo" | "all">("todo");
  const all = comments.data ?? [];
  const shown = filter === "todo" ? all.filter((c) => !c.replied) : all;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label={t("social.space.filter")}
          className="inline-flex rounded-full border border-line p-0.5"
        >
          {(["todo", "all"] as const).map((f) => (
            <button
              key={f}
              role="tab"
              type="button"
              aria-selected={filter === f}
              onClick={() => setFilter(f)}
              className={cn(
                "rounded-full px-4 py-1.5 text-sm font-medium focus-visible:outline-2",
                filter === f ? "bg-brand text-ink" : "text-muted hover:text-ink",
              )}
            >
              {t(`social.space.filter_${f}`)}
              {f === "todo" && ` (${all.filter((c) => !c.replied).length})`}
            </button>
          ))}
        </div>
        <Button
          variant="ghost"
          size="sm"
          loading={comments.isFetching}
          onClick={() => void comments.refetch()}
        >
          {t("social.space.refresh")}
        </Button>
      </div>
      <ErrorBanner error={comments.error} onRetry={() => void comments.refetch()} />
      {comments.isLoading ? (
        <Spinner />
      ) : shown.length === 0 ? (
        <EmptyState>
          {t(filter === "todo" ? "social.space.inboxZero" : "social.space.noComments")}
        </EmptyState>
      ) : (
        <ul className="flex flex-col gap-3">
          {shown.map((c) => (
            <CommentCard key={`${c.network}-${c.id}`} comment={c} />
          ))}
        </ul>
      )}
    </div>
  );
}

function CommentCard({ comment: c }: { comment: SocialComment }) {
  const { t } = useTranslation();
  const toast = useToast();
  const reply = useReplyToComment();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");

  const send = () =>
    reply.mutate(
      { network: c.network, comment_id: c.id, text: text.trim() },
      {
        onSuccess: () => {
          toast(t("social.space.replySent"), "success");
          setText("");
          setOpen(false);
        },
      },
    );

  return (
    <li>
      <Card className="flex flex-col gap-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{c.author}</span>
              <Badge tone="neutral">{t(`social.space.network.${c.network}`)}</Badge>
              {c.replied && (
                <Badge tone="brand">
                  <span className="inline-flex items-center gap-1">
                    <Check className="size-3" aria-hidden />
                    {t("social.space.answered")}
                  </span>
                </Badge>
              )}
            </div>
            <p className="text-xs text-muted">
              {formatDateTime(c.created_at, locale())}
              {c.post_excerpt && ` · ${t("social.space.under")} « ${c.post_excerpt} »`}
            </p>
          </div>
          {!open && (
            <Button size="sm" variant={c.replied ? "ghost" : "secondary"} onClick={() => setOpen(true)}>
              <CornerDownRight className="size-4" aria-hidden />
              {t("social.space.reply")}
            </Button>
          )}
        </div>
        <p className="whitespace-pre-line break-words text-sm">{c.text}</p>
        {c.replies.length > 0 && (
          <ul className="border-l-2 border-brand pl-3 text-sm text-muted">
            {c.replies.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        )}
        {open && (
          <div className="flex flex-col gap-2">
            <ErrorBanner error={reply.error} />
            <div className="flex flex-wrap gap-2" aria-label={t("social.space.quick")}>
              {QUICK.map((k) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setText(t(`social.space.quickText.${k}`))}
                  className="rounded-full border border-line px-3 py-1 text-xs hover:bg-brand-soft focus-visible:outline-2"
                >
                  {t(`social.space.quickLabel.${k}`)}
                </button>
              ))}
            </div>
            <Textarea
              autoFocus
              rows={3}
              maxLength={1000}
              aria-label={t("social.space.yourReply", { author: c.author })}
              placeholder={t("social.space.yourReply", { author: c.author })}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && text.trim()) send();
                if (e.key === "Escape") setOpen(false);
              }}
            />
            <div className="flex items-center gap-2">
              <Button size="sm" disabled={!text.trim()} loading={reply.isPending} onClick={send}>
                <MessageCircle className="size-4" aria-hidden />
                {t("social.space.sendReply")}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
                {t("common.cancel")}
              </Button>
              <span className="ml-auto hidden text-xs text-muted sm:inline">
                {t("social.space.shortcut")}
              </span>
            </div>
          </div>
        )}
      </Card>
    </li>
  );
}

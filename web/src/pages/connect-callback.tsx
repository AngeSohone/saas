import type { SocialLoginAccounts } from "@gnango/api-client";
import { Link, useNavigate } from "@tanstack/react-router";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  PageHeader,
  Spinner,
} from "@/components/ui";
import { useToast } from "@/components/toast";
import {
  useCompleteSocialLogin,
  useLinkFromLogin,
  useLinkPage,
  useOwnSocialAccounts,
} from "@/lib/queries";

export interface ConnectSearch {
  code?: string;
  state?: string;
  error?: string;
}

/**
 * `/connect/callback`: the network sent the owner back. Step 2 reads the accounts they administer (the code is
 * single-use, so it is spent once), step 3 links the one they choose.
 */
export function ConnectCallbackPage({ search }: { search: ConnectSearch }) {
  const { t } = useTranslation();
  const complete = useCompleteSocialLogin();
  const started = useRef(false);

  useEffect(() => {
    // React runs effects twice in dev: the code must be spent only once
    if (started.current || !search.code || !search.state) return;
    started.current = true;
    complete.mutate({ code: search.code, state: search.state });
  }, [search.code, search.state, complete]);

  const denied = !!search.error || !search.code || !search.state;
  return (
    <>
      <PageHeader title={t("connect.title")} />
      {denied ? (
        <EmptyState
          action={
            <Link to="/settings">
              <Button variant="secondary">{t("connect.back")}</Button>
            </Link>
          }
        >
          {t("connect.denied")}
        </EmptyState>
      ) : complete.isPending || complete.isIdle ? (
        <Spinner />
      ) : complete.data ? (
        <Choose found={complete.data} />
      ) : (
        <>
          <ErrorBanner error={complete.error} />
          <Link to="/settings">
            <Button variant="secondary">{t("connect.back")}</Button>
          </Link>
        </>
      )}
    </>
  );
}

function Choose({ found }: { found: SocialLoginAccounts }) {
  const { t } = useTranslation();
  const toast = useToast();
  const navigate = useNavigate();
  const accounts = useOwnSocialAccounts();
  const link = useLinkFromLogin();
  const linkPage = useLinkPage();

  if (!found.options.length)
    return (
      <EmptyState
        action={
          <Link to="/settings">
            <Button variant="secondary">{t("connect.back")}</Button>
          </Link>
        }
      >
        {t(`connect.none.${found.provider}`)}
      </EmptyState>
    );

  const isPage = found.provider === "meta_pages";
  return (
    <Card className="max-w-xl">
      <p className="mb-3 text-sm text-muted">
        {t(isPage ? "connect.choosePage" : "connect.choose")}
      </p>
      <ErrorBanner error={link.error ?? linkPage.error} />
      <ul className="flex flex-col gap-2">
        {found.options.map((o) => (
          <li
            key={o.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line p-3"
          >
            <span>
              <span className="block font-medium">{o.name}</span>
              <span className="block text-xs text-muted">
                {o.detail} · {o.id}
              </span>
              {!isPage && (
                <span className="block text-xs text-muted">
                  {t("connect.feeds", {
                    channels: o.channels
                      .map((c) => t(`social.channel.${c}`))
                      .join(", "),
                  })}
                </span>
              )}
            </span>
            <Button
              disabled={!isPage && !accounts.data}
              loading={
                isPage
                  ? linkPage.isPending && linkPage.variables?.account_id === o.id
                  : link.isPending && link.variables?.account_id === o.id
              }
              onClick={() =>
                isPage
                  ? linkPage.mutate(
                      { ticket: found.ticket, account_id: o.id },
                      {
                        onSuccess: () => {
                          toast(t("connect.pageLinked"), "success");
                          void navigate({ to: "/social" });
                        },
                      },
                    )
                  : link.mutate(
                  {
                    version: accounts.data!.version,
                    ticket: found.ticket,
                    account_id: o.id,
                    channels: o.channels,
                  },
                  {
                    onSuccess: (linked) => {
                      toast(
                        t(
                          linked.sharing === "manual"
                            ? "connect.linkedManualShare"
                            : "connect.linked",
                        ),
                        linked.sharing === "manual" ? "info" : "success",
                      );
                      void navigate({ to: "/settings" });
                    },
                  },
                )
              }
            >
              {t("connect.use")}
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

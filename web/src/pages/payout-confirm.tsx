import { CheckCircle2, XCircle } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { Button, Card, PageLoader } from "@/components/ui";
import { useConfirmPayoutAccount } from "@/lib/queries";

import { PublicLayout } from "./public/layout";

/** `/payout/confirm/{token}`: the link emailed to the owner; opening it activates the new payout account. */
export function PayoutConfirmPage({ token }: { token: string }) {
  const { t } = useTranslation();
  const confirm = useConfirmPayoutAccount();
  const sent = useRef(false);
  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    confirm.mutate(token);
  }, [confirm, token]);
  if (confirm.isPending || confirm.isIdle) return <PageLoader />;
  const ok = confirm.isSuccess;
  return (
    <PublicLayout>
      <Card className="flex flex-col items-center gap-3 py-8 text-center">
        {ok ? (
          <CheckCircle2 className="size-10 text-brand-text" aria-hidden />
        ) : (
          <XCircle className="size-10 text-danger" aria-hidden />
        )}
        <h1 className="font-display text-xl font-bold">
          {t(ok ? "payout.confirmedTitle" : "payout.confirmFailedTitle")}
        </h1>
        <p className="text-sm text-muted">
          {t(ok ? "payout.confirmedBody" : "payout.confirmFailedBody")}
        </p>
        <a href="/">
          <Button>{t("payout.backToApp")}</Button>
        </a>
      </Card>
    </PublicLayout>
  );
}

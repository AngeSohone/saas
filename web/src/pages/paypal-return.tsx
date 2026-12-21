import { CheckCircle2, Clock } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { Button, Card, ErrorBanner, PageHeader, Spinner } from "@/components/ui";
import { useCheckPayPalConnect, useStartPayPalConnect } from "@/lib/queries";

/** `/connect/paypal/return`: the owner is back from PayPal; payments are confirmed automatically if it is ready. */
export function PayPalReturnPage() {
  const { t } = useTranslation();
  const check = useCheckPayPalConnect();
  const resume = useStartPayPalConnect();
  const sent = useRef(false);
  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    check.mutate();
  }, [check]);
  if (check.isPending || check.isIdle) return <Spinner />;
  const ready = check.data?.ready;
  return (
    <>
      <PageHeader title={t("directPayments.paypalConnect.readyTitle")} />
      <ErrorBanner error={check.error ?? resume.error} />
      <Card className="flex max-w-xl flex-col items-center gap-3 py-8 text-center">
        {ready ? (
          <CheckCircle2 className="size-10 text-brand-text" aria-hidden />
        ) : (
          <Clock className="size-10 text-warning" aria-hidden />
        )}
        <p className="font-medium">
          {t(ready ? "directPayments.paypalConnect.ready" : "directPayments.paypalConnect.notReady")}
        </p>
        {!ready && (
          <Button loading={resume.isPending} onClick={() => resume.mutate()}>
            {t("directPayments.paypalConnect.retry")}
          </Button>
        )}
        <a href="/settings">
          <Button variant="secondary">{t("stripeConnect.back")}</Button>
        </a>
      </Card>
    </>
  );
}

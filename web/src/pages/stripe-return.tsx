import { CheckCircle2, Clock } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import {
  Button,
  Card,
  ErrorBanner,
  PageHeader,
  Spinner,
} from "@/components/ui";
import {
  useCheckStripeOnboarding,
  useStartStripeOnboarding,
} from "@/lib/queries";

/** `/connect/stripe/return`: the owner is back from Stripe's form; card payments turn on if it is complete. */
export function StripeReturnPage() {
  const { t } = useTranslation();
  const check = useCheckStripeOnboarding();
  const resume = useStartStripeOnboarding();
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
      <PageHeader title={t("stripeConnect.title")} />
      <ErrorBanner error={check.error ?? resume.error} />
      <Card className="flex max-w-xl flex-col items-center gap-3 py-8 text-center">
        {ready ? (
          <CheckCircle2 className="size-10 text-brand-text" aria-hidden />
        ) : (
          <Clock className="size-10 text-warning" aria-hidden />
        )}
        <p className="font-medium">
          {t(ready ? "stripeConnect.ready" : "stripeConnect.notReady")}
        </p>
        {!ready && (
          <Button loading={resume.isPending} onClick={() => resume.mutate()}>
            {t("stripeConnect.resume")}
          </Button>
        )}
        <a href="/settings">
          <Button variant="secondary">{t("stripeConnect.back")}</Button>
        </a>
      </Card>
    </>
  );
}

/** `/connect/stripe/refresh`: Stripe's link expired: a fresh one is requested at once. */
export function StripeRefreshPage() {
  const start = useStartStripeOnboarding();
  const sent = useRef(false);
  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    start.mutate();
  }, [start]);
  return start.error ? <ErrorBanner error={start.error} /> : <Spinner />;
}

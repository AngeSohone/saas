import { LogOut, MailOpen } from "lucide-react";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/auth/auth";
import { Button, Card } from "@/components/ui";
import { useShop } from "@/shop";

/**
 * Signed in but member of no shop. Shops are opened by platform admins, who invite the owner
 * (self-service creation is off by default: `SELF_SERVICE_SHOPS`), so this page only explains what to do.
 */
export function OnboardingPage() {
  const { t } = useTranslation();
  const { logout } = useAuth();
  const { me } = useShop();

  return (
    <div className="flex min-h-dvh items-center justify-center bg-brand-soft px-4 py-10">
      <Card className="w-full max-w-lg p-8 text-center">
        <div className="mx-auto mb-4 flex size-14 items-center justify-center rounded-2xl bg-brand-soft text-brand-text">
          <MailOpen className="size-7" aria-hidden />
        </div>
        <h1 className="font-display text-2xl font-semibold">{t("onboarding.waitingTitle")}</h1>
        <p className="mt-3 text-muted">{t("onboarding.waitingBody")}</p>
        <p className="mt-3 text-sm text-muted">{t("onboarding.waitingContact")}</p>
        {me?.email && <p className="mt-6 text-sm font-medium">{me.email}</p>}
        <Button variant="secondary" className="mt-6" onClick={() => void logout()}>
          <LogOut className="size-4" aria-hidden />
          {t("nav.logout")}
        </Button>
      </Card>
    </div>
  );
}

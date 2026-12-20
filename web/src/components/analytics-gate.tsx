import { Link } from "@tanstack/react-router";
import { Lock } from "lucide-react";
import { type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button, Card } from "@/components/ui";
import { useShop } from "@/shop";

/** The analysis belongs to the Business plan: other plans see what it offers and how to get it. */
export function AnalyticsGate({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const shop = useShop();
  if (shop.has("analytics")) return <>{children}</>;
  return (
    <Card className="mx-auto mt-8 flex max-w-xl flex-col items-center gap-3 py-10 text-center">
      <Lock className="size-8 text-muted" aria-hidden />
      <h2 className="font-display text-xl font-semibold">{t("analytics.locked.title")}</h2>
      <p className="text-sm text-muted">{t("analytics.locked.text")}</p>
      {shop.can("account.billing.manage") && (
        <Link to="/billing">
          <Button>{t("analytics.locked.cta")}</Button>
        </Link>
      )}
    </Card>
  );
}

/** Tabs between the two analysis screens. */
export function AnalyticsTabs({ active }: { active: "overview" | "monthly" }) {
  const { t } = useTranslation();
  const shop = useShop();
  return (
    <div className="mb-4 flex gap-2" role="tablist">
      <Link to="/analytics">
        <Button variant={active === "overview" ? "primary" : "secondary"}>{t("analytics.tabs.overview")}</Button>
      </Link>
      {shop.can("catalog.cost.read") && (
        <Link to="/analytics/monthly">
          <Button variant={active === "monthly" ? "primary" : "secondary"}>{t("analytics.tabs.monthly")}</Button>
        </Link>
      )}
    </div>
  );
}

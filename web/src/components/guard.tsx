import {
  Link,
  Outlet,
  useNavigate,
  useRouterState,
} from "@tanstack/react-router";
import { useEffect } from "react";
import { Lock } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button, Card, PageLoader } from "@/components/ui";
import { BlockedPage } from "@/pages/billing";
import { type Permission, useShop } from "@/shop";

/** What each shop page needs (first match wins), the same rules as the menu. The APIs check anyway. */
const RULES: [RegExp, Permission][] = [
  [/^\/products\/(new|import)$|^\/products\/[^/]+\/edit$/, "catalog.write"],
  [/^\/products/, "catalog.read"],
  [/^\/stock/, "inventory.stock.read"],
  [/^\/counts/, "inventory.stock.count"],
  [/^\/transfers/, "inventory.stock.read"],
  [/^\/customers/, "sales.customers.read"],
  [/^\/connect\//, "marketing.channels.manage"],
  [/^\/(orders|payments|sales)/, "sales.read"],
  [/^\/supplies\/new$/, "inventory.supply.write"],
  [/^\/supplies/, "inventory.stock.read"],
  [/^\/providers/, "catalog.providers.read"],
  [/^\/categories/, "catalog.write"],
  [/^\/team/, "account.members.manage"],
  [/^\/settings/, "account.shop.write"],
  [/^\/billing/, "account.billing.manage"],
];

/**
 * The page, or why it is not shown, decided before the page asks the API anything (a stale link, or the
 * page you were on before signing in with another account, would otherwise end in a 403).
 */
export function GuardedOutlet() {
  // the page the Outlet actually shows (its match): during a navigation `location` is already the next URL while the
  // Outlet still renders the previous match, so guarding `location` would let that page fire its requests
  const pathname = useRouterState({
    select: (s) => s.matches.at(-1)?.pathname ?? s.location.pathname,
  });
  const shop = useShop();
  if (pathname.startsWith("/admin") || pathname.startsWith("/invitations/"))
    return <Outlet />;
  // shop pages never render without a shop: they would only collect 403s
  if (!shop.current)
    return shop.me?.isAdmin ? <ToAdmin pathname={pathname} /> : <PageLoader />;
  if (shop.plan?.blocked && !pathname.startsWith("/billing"))
    return <BlockedPage />;
  const needed = RULES.find(([pattern]) => pattern.test(pathname))?.[1];
  return needed && !shop.can(needed) ? <Restricted /> : <Outlet />;
}

/** A platform admin on a shop page (e.g. back from sign-in): go to the shops console. */
function ToAdmin({ pathname }: { pathname: string }) {
  const navigate = useNavigate();
  useEffect(() => {
    void navigate({ to: "/admin/shops", replace: true });
  }, [navigate, pathname]);
  return <PageLoader />;
}

function Restricted() {
  const { t } = useTranslation();
  const shop = useShop();
  return (
    <Card className="mx-auto mt-10 max-w-lg p-8 text-center">
      <div className="mx-auto mb-4 flex size-12 items-center justify-center rounded-2xl bg-warning-soft text-warning">
        <Lock className="size-6" aria-hidden />
      </div>
      <h1 className="font-display text-xl font-semibold">
        {t("access.title")}
      </h1>
      <p className="mt-2 text-muted">
        {t("access.body", {
          role: t(`team.roles.${shop.current?.role ?? "vendor"}`).toLowerCase(),
          shop: shop.current?.name ?? "",
        })}
      </p>
      <Link to="/" className="mt-6 inline-block">
        <Button>{t("access.home")}</Button>
      </Link>
    </Card>
  );
}

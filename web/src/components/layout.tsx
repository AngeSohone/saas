import { Link, useRouterState } from "@tanstack/react-router";
import {
  Boxes,
  ArrowLeftRight,
  ChevronDown,
  BookUser,
  ClipboardCheck,
  ClipboardList,
  BarChart3,
  Share2,
  Gauge,
  ShoppingCart,
  Wallet,
  FolderTree,
  Home,
  Rocket,
  LogOut,
  Menu,
  Package,
  Plug,
  Landmark,
  Tag,
  CreditCard,
  Store,
  Settings,
  Truck,
  Contact,
  Users,
  Warehouse,
  X,
  Link2,
} from "lucide-react";
import { type ComponentType, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/auth/auth";
import { GuardedOutlet } from "@/components/guard";
import { PlanBanner } from "@/components/plan";
import { WalkthroughPlayer } from "@/components/walkthrough";
import { useWalkthrough } from "@/lib/walkthrough";
import { SaleNotifications } from "@/components/sale-notifications";
import { LANGUAGES } from "@/i18n";
import { useShopProfile } from "@/lib/queries";
import { cn } from "@/lib/utils";
import { type Permission, useShop } from "@/shop";

interface NavItem {
  to: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
  permission?: Permission;
  admin?: boolean;
}

interface NavGroup {
  id: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
  children: NavItem[];
}

const isGroup = (e: NavItem | NavGroup): e is NavGroup => "children" in e;
const under = (pathname: string, to: string) =>
  pathname === to || pathname.startsWith(`${to}/`);

const linkClass =
  "flex h-11 items-center gap-3 rounded-md px-3 text-ink/80 hover:bg-brand-soft";
const activeLink = { className: "bg-brand-soft font-medium text-brand-dark" };

/** Collapsible section; opens by itself when the current page is one of its entries. */
function NavSection({
  group,
  onNavigate,
}: {
  group: NavGroup;
  onNavigate: () => void;
}) {
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const current = group.children.some((c) => under(pathname, c.to));
  const [open, setOpen] = useState(current);
  useEffect(() => {
    if (current) setOpen(true);
  }, [current]);
  const Icon = group.icon;
  const id = `nav-${group.id}`;
  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className={cn(
          linkClass,
          "w-full",
          current && "font-medium text-brand-dark",
        )}
      >
        <Icon className="size-5 shrink-0" aria-hidden />
        <span className="flex-1 text-left">{group.label}</span>
        <ChevronDown
          className={cn(
            "size-4 text-muted transition-transform",
            open && "rotate-180",
          )}
          aria-hidden
        />
      </button>
      {open && (
        <div
          id={id}
          className="ml-4 mt-1 flex flex-col gap-1 border-l border-line pl-2"
        >
          {group.children.map(({ to, label, icon: ChildIcon }) => (
            <Link
              key={to}
              to={to}
              onClick={onNavigate}
              className={cn(linkClass, "h-10")}
              activeProps={activeLink}
            >
              <ChildIcon className="size-4 shrink-0" aria-hidden />
              {label}
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

/** The shop's own logo when its owner has set one, Gnango's otherwise (platform admins have no shop). */
function BrandLogo({ className }: { className: string }) {
  const { t } = useTranslation();
  const shop = useShop();
  const profile = useShopProfile({ enabled: !!shop.current });
  const logo = profile.data?.logo;
  return logo ? (
    <img src={logo} alt={profile.data?.name ?? ""} className={cn("w-auto object-contain", className)} />
  ) : (
    <img src="/logo.png" alt={t("app.name")} className={cn("w-auto", className)} />
  );
}

export function AppShell() {
  const { t, i18n } = useTranslation();
  const { logout } = useAuth();
  const shop = useShop();
  const [open, setOpen] = useState(false);

  const items: (NavItem | NavGroup)[] = [
    { to: "/", label: t("nav.dashboard"), icon: Home },
    {
      to: "/analytics",
      label: t("nav.analytics"),
      icon: BarChart3,
      permission: "sales.read",
    },
    {
      to: "/social",
      label: t("nav.social"),
      icon: Share2,
      permission: "marketing.campaigns.publish",
    },
    { to: "/getting-started", label: t("nav.gettingStarted"), icon: Rocket },
    {
      id: "stock",
      label: t("nav.stock"),
      icon: Warehouse,
      children: [
        {
          to: "/stock",
          label: t("nav.stockLevels"),
          icon: Gauge,
          permission: "inventory.stock.read",
        },
        {
          to: "/products",
          label: t("nav.products"),
          icon: Package,
          permission: "catalog.read",
        },
        {
          to: "/categories",
          label: t("nav.categories"),
          icon: FolderTree,
          permission: "catalog.write",
        },
        {
          to: "/counts",
          label: t("nav.counts"),
          icon: ClipboardCheck,
          permission: "inventory.stock.count",
        },
        {
          to: "/transfers",
          label: t("nav.transfers"),
          icon: ArrowLeftRight,
          permission: "inventory.stock.read",
        },
        {
          to: "/supplies",
          label: t("nav.supplies"),
          icon: Truck,
          permission: "inventory.stock.read",
        },
      ],
    },
    {
      to: "/sales",
      label: t("nav.sales"),
      icon: ShoppingCart,
      permission: "sales.read",
    },
    {
      to: "/orders",
      label: t("nav.orders"),
      icon: ClipboardList,
      permission: "sales.read",
    },
    {
      to: "/payments",
      label: t("nav.payments"),
      icon: Wallet,
      permission: "sales.read",
    },
    {
      to: "/customers",
      label: t("nav.customers"),
      icon: BookUser,
      permission: "sales.customers.read",
    },
    {
      to: "/providers",
      label: t("nav.providers"),
      icon: Boxes,
      permission: "catalog.providers.read",
    },
    {
      to: "/team",
      label: t("nav.team"),
      icon: Users,
      permission: "account.members.manage",
    },
    {
      to: "/settings",
      label: t("nav.settings"),
      icon: Settings,
      permission: "account.shop.write",
    },
    {
      to: "/billing",
      label: t("nav.billing"),
      icon: CreditCard,
      permission: "account.billing.manage",
    },
    { to: "/admin/shops", label: t("nav.shops"), icon: Store, admin: true },
    {
      to: "/admin/customers",
      label: t("nav.adminCustomers"),
      icon: Contact,
      admin: true,
    },
    { to: "/admin/plans", label: t("nav.adminPlans"), icon: Tag, admin: true },
    {
      to: "/admin/earnings",
      label: t("nav.adminEarnings"),
      icon: Landmark,
      admin: true,
    },
    {
      to: "/admin/integrations",
      label: t("nav.integrations"),
      icon: Plug,
      admin: true,
    },
    {
      to: "/admin/portfolio",
      label: t("nav.adminPortfolio"),
      icon: Link2,
      admin: true,
    },
  ];
  const visible = (i: NavItem) =>
    i.admin
      ? !!shop.me?.isAdmin
      : !!shop.current && (!i.permission || shop.can(i.permission));

  // the video lights up the menu: on a phone it has to be open for that chapter, and closed after
  const tourTarget = useWalkthrough();
  useEffect(() => {
    setOpen(tourTarget.open && tourTarget.target === "nav");
  }, [tourTarget.open, tourTarget.target]);

  const nav = (
    <nav
      data-tour="nav"
      className="flex flex-1 flex-col gap-1"
      aria-label="Navigation"
    >
      {items.map((entry) => {
        if (isGroup(entry)) {
          const children = entry.children.filter(visible);
          return children.length ? (
            <NavSection
              key={entry.id}
              group={{ ...entry, children }}
              onNavigate={() => setOpen(false)}
            />
          ) : null;
        }
        if (!visible(entry)) return null;
        const { to, label, icon: Icon } = entry;
        return (
          <Link
            key={to}
            to={to}
            onClick={() => setOpen(false)}
            activeOptions={{ exact: to === "/" }}
            className={linkClass}
            activeProps={activeLink}
          >
            <Icon className="size-5 shrink-0" aria-hidden />
            {label}
          </Link>
        );
      })}
    </nav>
  );

  const footer = (
    <div className="flex flex-col gap-3 border-t border-line pt-4 text-sm">
      {shop.memberships.length > 1 && (
        <label className="flex flex-col gap-1">
          <span className="text-muted">{t("nav.shop")}</span>
          <select
            className="h-10 rounded-md border border-line bg-surface px-2"
            value={shop.current?.shop_id}
            onChange={(e) => shop.select(e.target.value)}
          >
            {shop.memberships.map((m) => (
              <option key={m.shop_id} value={m.shop_id}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <div
        className="flex items-center gap-2"
        role="group"
        aria-label={t("nav.language")}
      >
        {LANGUAGES.map((lng) => (
          <button
            key={lng}
            type="button"
            onClick={() => void i18n.changeLanguage(lng)}
            aria-pressed={i18n.language === lng}
            className={cn(
              "h-8 rounded-md px-2 uppercase",
              i18n.language === lng
                ? "bg-brand text-ink"
                : "text-muted hover:bg-canvas",
            )}
          >
            {lng}
          </button>
        ))}
      </div>
      <div className="truncate text-muted" title={shop.me?.email ?? ""}>
        {shop.me?.name || shop.me?.email}
        {shop.current && (
          <span className="block text-xs">
            {t(`team.roles.${shop.current.role}`)}
          </span>
        )}
        {shop.me?.isAdmin && (
          <span className="block text-xs">{t("team.roles.admin")}</span>
        )}
      </div>
      <button
        type="button"
        onClick={() => void logout()}
        className="flex h-10 items-center gap-2 rounded-md px-2 text-muted hover:bg-canvas"
      >
        <LogOut className="size-4" aria-hidden />
        {t("nav.logout")}
      </button>
    </div>
  );

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[16rem_1fr]">
      <header className="no-print sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-surface px-4 lg:hidden">
        <span className="font-display flex items-center gap-2 font-bold text-brand-dark">
          <BrandLogo className="h-7 max-w-28" />
          {shop.current?.name}
        </span>
        <div className="flex items-center">
          <span data-tour="bell">
            <SaleNotifications />
          </span>
          <button
            type="button"
            onClick={() => setOpen(!open)}
            aria-label="Menu"
            aria-expanded={open}
            className="p-2"
          >
            {open ? <X className="size-6" /> : <Menu className="size-6" />}
          </button>
        </div>
      </header>
      <aside
        className={cn(
          "no-print fixed inset-y-0 left-0 z-40 flex w-64 flex-col gap-6 border-r border-line bg-surface p-4 transition-transform lg:sticky lg:top-0 lg:h-dvh lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex flex-col items-start gap-2 px-2 pt-2">
          <div className="flex w-full items-center justify-between">
            <BrandLogo className="h-10 max-w-40" />
            <span data-tour="bell">
              <SaleNotifications announce />
            </span>
          </div>
          <div className="min-w-0 max-w-full">
            <div className="truncate text-sm text-muted">
              {shop.current?.name ??
                (shop.me?.isAdmin ? t("nav.platform") : "")}
            </div>
          </div>
        </div>
        {nav}
        {footer}
      </aside>
      {open && (
        <div
          className="fixed inset-0 z-30 bg-ink/30 lg:hidden"
          onClick={() => setOpen(false)}
          aria-hidden
        />
      )}
      <main
        data-tour="page"
        className="mx-auto w-full max-w-6xl px-4 py-6 lg:px-8 lg:py-10"
      >
        {shop.current && <PlanBanner />}
        <GuardedOutlet />
      </main>
      <WalkthroughPlayer />
    </div>
  );
}

import {
  createRootRoute,
  createRoute,
  createRouter,
  Outlet,
  useLocation,
} from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/auth/auth";
import { AppShell } from "@/components/layout";
import { EmptyState, PageLoader } from "@/components/ui";
import { CategoriesPage } from "@/pages/categories";
import { CountDetailPage, CountsPage } from "@/pages/counts";
import { DashboardPage } from "@/pages/dashboard";
import { InvitationPage } from "@/pages/invitation";
import { LoginPage } from "@/pages/login";
import { OnboardingPage } from "@/pages/onboarding";
import { ProductDetailPage } from "@/pages/product-detail";
import { GettingStartedPage } from "@/pages/getting-started";
import { ImportPage } from "@/pages/import";
import { ProductFormPage } from "@/pages/product-form";
import { ProductsPage } from "@/pages/products";
import { ProviderDetailPage } from "@/pages/provider-detail";
import { ProvidersPage } from "@/pages/providers";
import { SettingsPage } from "@/pages/settings";
import { StockPage } from "@/pages/stock";
import {
  ConnectCallbackPage,
  type ConnectSearch,
} from "@/pages/connect-callback";
import { CustomerDetailPage, CustomersPage } from "@/pages/customers";
import { PublicLayout, PublicNotFound } from "@/pages/public/layout";
import { useShopBySlug } from "@/lib/sales-queries";
import { hostShopSlug } from "@/lib/shop-host";
import { PrivatePortfolio } from "@/pages/public/portfolio";
import { CartPage } from "@/pages/public/cart";
import { CatalogPage } from "@/pages/public/catalog";
import { CourierPage } from "@/pages/public/courier";
import { OrderStatusPage, SalesSandboxPage } from "@/pages/public/order";
import { ReceiptPage } from "@/pages/public/receipt";
import { PayoutConfirmPage } from "@/pages/payout-confirm";
import { PayPalReturnPage } from "@/pages/paypal-return";
import { StripeRefreshPage, StripeReturnPage } from "@/pages/stripe-return";
import { ReviewPage } from "@/pages/public/review";
import {
  type StorefrontSearch,
  StorefrontPage,
} from "@/pages/public/storefront";
import {
  OrderDetailPage,
  OrdersPage,
  PaymentsPage,
  SalesPage,
} from "@/pages/sales";
import { NotificationsPage } from "@/pages/notifications";
import { SuppliesPage } from "@/pages/supplies";
import { SupplyDetailPage } from "@/pages/supply-detail";
import { SupplyNewPage } from "@/pages/supply-new";
import { TeamPage } from "@/pages/team";
import { TransfersPage } from "@/pages/transfers";
import { IntegrationPage } from "@/pages/admin/integration";
import { IntegrationsPage } from "@/pages/admin/integrations";
import { AdminEarningsPage } from "@/pages/admin/earnings";
import { AnalyticsPage } from "@/pages/analytics";
import { MonthlyAnalyticsPage } from "@/pages/analytics-monthly";
import { SocialPage } from "@/pages/social";
import { AdminPlansPage } from "@/pages/admin/plans";
import { AdminCustomersPage } from "@/pages/admin/customers";
import { AdminShopPage } from "@/pages/admin/shop";
import { AdminPortfolioPage } from "@/pages/admin/portfolio";
import { ShopsPage } from "@/pages/admin/shops";
import { BillingPage, SandboxCheckoutPage } from "@/pages/billing";
import { useShop } from "@/shop";

/** Customer-facing pages (payment link, order, receipt): no sign-in, no shop chrome. */
const PUBLIC_PREFIXES = ["/p/", "/c/", "/o/", "/r/", "/d/", "/pay/sandbox/"];

/** `awa.example.com/`: the catalogue of the shop that has this subdomain, with no redirect. */
function ShopHome({ slug }: { slug: string }) {
  const shop = useShopBySlug(slug);
  if (shop.isLoading) return <PageLoader />;
  if (!shop.data) return <PublicNotFound />;
  return (
    <CatalogPage
      shopId={shop.data.shop_id}
      channel={
        new URLSearchParams(window.location.search).get("ch") ?? undefined
      }
    />
  );
}

/** Public pages first; signed out → login; signed in without a shop → onboarding (unless accepting an invitation); else the app. */
function Gate() {
  const { pathname } = useLocation();
  if (hostShopSlug && pathname === "/")
    return (
      <PublicLayout>
        <ShopHome slug={hostShopSlug} />
      </PublicLayout>
    );
  if (pathname === "/portfolio") return <PrivatePortfolio />;
  if (PUBLIC_PREFIXES.some((p) => pathname.startsWith(p)))
    return (
      <PublicLayout>
        <Outlet />
      </PublicLayout>
    );
  return <PrivateGate pathname={pathname} />;
}

function PrivateGate({ pathname }: { pathname: string }) {
  const auth = useAuth();
  const shop = useShop();
  if (auth.status === "loading") return <PageLoader />;
  if (auth.status === "signedOut") return <LoginPage />;
  if (shop.loading) return <PageLoader />;
  if (pathname.startsWith("/invitations/")) return <Outlet />;
  if (!shop.current && !shop.me?.isAdmin) return <OnboardingPage />;
  return <AppShell />;
}

function NotFound() {
  const { t } = useTranslation();
  return <EmptyState>{t("errors.notFound.body")}</EmptyState>;
}

const root = createRootRoute({ component: Gate, notFoundComponent: NotFound });
const route = <P extends string>(path: P, component: () => React.ReactNode) =>
  createRoute({ getParentRoute: () => root, path, component });

const productRoute = createRoute({
  getParentRoute: () => root,
  path: "/products/$productId",
  component: function Product() {
    const { productId } = productRoute.useParams();
    return <ProductDetailPage productId={productId} />;
  },
});
const productEditRoute = createRoute({
  getParentRoute: () => root,
  path: "/products/$productId/edit",
  component: function ProductEdit() {
    const { productId } = productEditRoute.useParams();
    return <ProductFormPage key={productId} productId={productId} />;
  },
});
const supplyNewRoute = createRoute({
  getParentRoute: () => root,
  path: "/supplies/new",
  validateSearch: (search: Record<string, unknown>): { provider?: string } =>
    typeof search.provider === "string" ? { provider: search.provider } : {},
  component: function SupplyNew() {
    const { provider } = supplyNewRoute.useSearch();
    return <SupplyNewPage providerId={provider} />;
  },
});
const supplyRoute = createRoute({
  getParentRoute: () => root,
  path: "/supplies/$supplyId",
  component: function Supply() {
    const { supplyId } = supplyRoute.useParams();
    return <SupplyDetailPage supplyId={supplyId} />;
  },
});
const countRoute = createRoute({
  getParentRoute: () => root,
  path: "/counts/$countId",
  component: function Count() {
    const { countId } = countRoute.useParams();
    return <CountDetailPage countId={countId} />;
  },
});
const providerRoute = createRoute({
  getParentRoute: () => root,
  path: "/providers/$providerId",
  component: function ProviderRoute() {
    const { providerId } = providerRoute.useParams();
    return <ProviderDetailPage providerId={providerId} />;
  },
});
const invitationRoute = createRoute({
  getParentRoute: () => root,
  path: "/invitations/$token",
  component: function Invitation() {
    const { token } = invitationRoute.useParams();
    return <InvitationPage token={token} />;
  },
});

/** Platform pages: admins only (the API refuses anyone else anyway). */
function AdminOnly({ children }: { children: React.ReactNode }) {
  return useShop().me?.isAdmin ? children : <NotFound />;
}
const integrationRoute = createRoute({
  getParentRoute: () => root,
  path: "/admin/integrations/$provider",
  component: function IntegrationRoute() {
    const { provider } = integrationRoute.useParams();
    return (
      <AdminOnly>
        <IntegrationPage provider={provider} />
      </AdminOnly>
    );
  },
});

const adminShopRoute = createRoute({
  getParentRoute: () => root,
  path: "/admin/shops/$shopId",
  component: function AdminShopRoute() {
    const { shopId } = adminShopRoute.useParams();
    return (
      <AdminOnly>
        <AdminShopPage shopId={shopId} />
      </AdminOnly>
    );
  },
});

const sandboxRoute = createRoute({
  getParentRoute: () => root,
  path: "/billing/sandbox/$paymentId",
  component: function SandboxRoute() {
    const { paymentId } = sandboxRoute.useParams();
    return <SandboxCheckoutPage paymentId={paymentId} />;
  },
});

const str = (v: unknown) => (typeof v === "string" && v ? v : undefined);
const storefrontRoute = createRoute({
  getParentRoute: () => root,
  path: "/p/$shopId/$productId",
  validateSearch: (search: Record<string, unknown>): StorefrontSearch => ({
    v: str(search.v),
    c: str(search.c),
    ch: str(search.ch),
  }),
  component: function Storefront() {
    const { shopId, productId } = storefrontRoute.useParams();
    const search = storefrontRoute.useSearch();
    return (
      <StorefrontPage shopId={shopId} productId={productId} search={search} />
    );
  },
});
const catalogRoute = createRoute({
  getParentRoute: () => root,
  path: "/c/$shopId",
  validateSearch: (search: Record<string, unknown>) => ({ ch: str(search.ch) }),
  component: function Catalog() {
    const { shopId } = catalogRoute.useParams();
    const { ch } = catalogRoute.useSearch();
    return <CatalogPage shopId={shopId} channel={ch} />;
  },
});
const cartRoute = createRoute({
  getParentRoute: () => root,
  path: "/c/$shopId/cart",
  component: function Cart() {
    const { shopId } = cartRoute.useParams();
    return <CartPage shopId={shopId} />;
  },
});
const publicOrderRoute = createRoute({
  getParentRoute: () => root,
  path: "/o/$token",
  component: function PublicOrder() {
    const { token } = publicOrderRoute.useParams();
    return <OrderStatusPage token={token} />;
  },
});
const salesSandboxRoute = createRoute({
  getParentRoute: () => root,
  path: "/pay/sandbox/$paymentId",
  validateSearch: (search: Record<string, unknown>): { t: string } => ({
    t: str(search.t) ?? "",
  }),
  component: function SalesSandbox() {
    const { paymentId } = salesSandboxRoute.useParams();
    const { t } = salesSandboxRoute.useSearch();
    return <SalesSandboxPage paymentId={paymentId} token={t} />;
  },
});
const courierRoute = createRoute({
  getParentRoute: () => root,
  path: "/d/$token",
  component: function Courier() {
    const { token } = courierRoute.useParams();
    return <CourierPage token={token} />;
  },
});
const receiptRoute = createRoute({
  getParentRoute: () => root,
  path: "/r/$token",
  component: function Receipt() {
    const { token } = receiptRoute.useParams();
    return <ReceiptPage token={token} />;
  },
});
const reviewRoute = createRoute({
  getParentRoute: () => root,
  path: "/review/$token",
  component: function Review() {
    const { token } = reviewRoute.useParams();
    return <ReviewPage token={token} />;
  },
});
const payoutConfirmRoute = createRoute({
  getParentRoute: () => root,
  path: "/payout/confirm/$token",
  component: function PayoutConfirm() {
    const { token } = payoutConfirmRoute.useParams();
    return <PayoutConfirmPage token={token} />;
  },
});
const connectRoute = createRoute({
  getParentRoute: () => root,
  path: "/connect/callback",
  validateSearch: (search: Record<string, unknown>): ConnectSearch => ({
    code: str(search.code),
    state: str(search.state),
    error: str(search.error),
  }),
  component: function Connect() {
    return <ConnectCallbackPage search={connectRoute.useSearch()} />;
  },
});
const orderRoute = createRoute({
  getParentRoute: () => root,
  path: "/orders/$orderId",
  component: function Order() {
    const { orderId } = orderRoute.useParams();
    return <OrderDetailPage orderId={orderId} />;
  },
});
const customerRoute = createRoute({
  getParentRoute: () => root,
  path: "/customers/$customerId",
  component: function Customer() {
    const { customerId } = customerRoute.useParams();
    return <CustomerDetailPage customerId={customerId} />;
  },
});

const routeTree = root.addChildren([
  storefrontRoute,
  publicOrderRoute,
  salesSandboxRoute,
  courierRoute,
  catalogRoute,
  cartRoute,
  receiptRoute,
  reviewRoute,
  payoutConfirmRoute,
  route("/", DashboardPage),
  route("/getting-started", GettingStartedPage),
  route("/products", ProductsPage),
  route("/products/new", () => <ProductFormPage />),
  route("/products/import", ImportPage),
  productRoute,
  productEditRoute,
  route("/stock", StockPage),
  route("/counts", CountsPage),
  countRoute,
  route("/transfers", TransfersPage),
  route("/sales", SalesPage),
  route("/orders", OrdersPage),
  route("/analytics", AnalyticsPage),
  route("/analytics/monthly", MonthlyAnalyticsPage),
  route("/social", SocialPage),
  route("/notifications", NotificationsPage),
  orderRoute,
  connectRoute,
  route("/connect/stripe/return", StripeReturnPage),
  route("/connect/paypal/return", PayPalReturnPage),
  route("/connect/stripe/refresh", StripeRefreshPage),
  route("/customers", CustomersPage),
  customerRoute,
  route("/payments", PaymentsPage),
  route("/supplies", SuppliesPage),
  supplyNewRoute,
  supplyRoute,
  route("/providers", ProvidersPage),
  providerRoute,
  route("/categories", CategoriesPage),
  route("/team", TeamPage),
  route("/settings", SettingsPage),
  route("/billing", BillingPage),
  sandboxRoute,
  invitationRoute,
  route("/admin/customers", () => (
    <AdminOnly>
      <AdminCustomersPage />
    </AdminOnly>
  )),
  route("/admin/earnings", () => (
    <AdminOnly>
      <AdminEarningsPage />
    </AdminOnly>
  )),
  route("/admin/plans", () => (
    <AdminOnly>
      <AdminPlansPage />
    </AdminOnly>
  )),
  route("/admin/integrations", () => (
    <AdminOnly>
      <IntegrationsPage />
    </AdminOnly>
  )),
  integrationRoute,
  route("/admin/portfolio", () => (
    <AdminOnly>
      <AdminPortfolioPage />
    </AdminOnly>
  )),
  route("/admin/shops", () => (
    <AdminOnly>
      <ShopsPage />
    </AdminOnly>
  )),
  adminShopRoute,
]);

export function makeRouter() {
  return createRouter({
    routeTree,
    defaultPreload: "intent",
    scrollRestoration: true,
  });
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof makeRouter>;
  }
}

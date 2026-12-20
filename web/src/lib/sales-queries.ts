import {
  type Customer,
  ifMatch,
  type OrderStatus,
  type PublicOrder,
  type SalePaymentMethod,
  type SalePaymentStatus,
  type SalesChannel,
  type Socials,
  unwrap,
} from "@gnango/api-client";
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { api } from "@/api";
import { config } from "@/config";
import { useInvalidate, useKey } from "@/lib/queries";

const PAGE = 10;

// --- the customer book ----------------------------------------------------------------------------------
export function useCustomers(q: string, cursor?: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("customers", "list", q, cursor ?? ""),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/customers", {
          params: { query: { q: q || undefined, cursor, limit: PAGE } },
        }),
      ),
  });
}

/** Record that the customer agreed to WhatsApp news, or stopped. */
export function useSetWhatsAppConsent(customerId: string) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (granted: boolean) =>
      unwrap(
        api.sales.PUT("/api/v1/customers/{customer_id}/whatsapp-consent", {
          params: { path: { customer_id: customerId } },
          body: { granted },
        }),
      ),
    onSettled: () => invalidate("customers"),
  });
}

/** Send the customer the opt-in message (a template approved by Meta); they answer on WhatsApp. */
export function useRequestWhatsAppConsent(customerId: string) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.sales.POST(
          "/api/v1/customers/{customer_id}/whatsapp-consent/request",
          { params: { path: { customer_id: customerId } } },
        ),
      ),
    onSettled: () => invalidate("customers"),
  });
}

/** Platform admins: the customers of every shop (one record per shop). */
export function useAdminCustomers(q: string, cursor?: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("admin-customers", "list", q, cursor ?? ""),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/admin/customers", {
          params: { query: { q: q || undefined, cursor, limit: PAGE } },
        }),
      ),
  });
}

/** One customer record and the same person's records in the other shops. */
export function useAdminCustomer(id: string | null) {
  const key = useKey();
  return useQuery({
    queryKey: key("admin-customers", id),
    enabled: id !== null,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/admin/customers/{customer_id}", {
          params: { path: { customer_id: id! } },
        }),
      ),
  });
}

export function useCustomer(id: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("customers", id),
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/customers/{customer_id}", {
          params: { path: { customer_id: id } },
        }),
      ),
  });
}

export interface CustomerInput {
  name: string;
  email?: string | null;
  socials: Socials;
  notes?: string | null;
}

export function useCreateCustomer() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: CustomerInput & { phone: string }) =>
      unwrap(api.sales.POST("/api/v1/customers", { body })),
    onSettled: () => invalidate("customers"),
  });
}

export function useUpdateCustomer(customer: Customer | undefined) {
  const queryClient = useQueryClient();
  const key = useKey();
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: CustomerInput) =>
      unwrap(
        api.sales.PATCH("/api/v1/customers/{customer_id}", {
          params: { path: { customer_id: customer!.id } },
          headers: ifMatch(customer!.version),
          body,
        }),
      ),
    onSuccess: (c) => queryClient.setQueryData(key("customers", c.id), c),
    onSettled: () => invalidate("customers"),
  });
}

// --- orders, payments, sales ----------------------------------------------------------------------------
export interface OrderFilters {
  status?: OrderStatus;
  channel?: SalesChannel;
  customer_id?: string;
  cursor?: string;
  limit?: number;
}

export function useOrders(filters: OrderFilters) {
  const key = useKey();
  return useQuery({
    queryKey: key("orders", "list", filters),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/orders", {
          params: { query: { limit: PAGE, ...filters } },
        }),
      ),
  });
}

export function useOrder(id: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("orders", id),
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/orders/{order_id}", {
          params: { path: { order_id: id } },
        }),
      ),
    // an online order changes on its own (stock held, paid, expired): follow it while it is open
    refetchInterval: (q) =>
      q.state.data &&
      ["placed", "awaiting_payment"].includes(q.state.data.status)
        ? 5000
        : false,
  });
}

export function useCancelOrder() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, reason }: { id: string; reason?: string }) =>
      unwrap(
        api.sales.POST("/api/v1/orders/{order_id}/cancel", {
          params: { path: { order_id: id } },
          body: { reason: reason || null },
        }),
      ),
    onSettled: () => invalidate("orders", "stock", "payments"),
  });
}

/** The owner received the PayPal or bank payment: the order is paid. */
export function useConfirmManualPayment() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.sales.POST("/api/v1/orders/{order_id}/confirm-payment", {
          params: { path: { order_id: id } },
        }),
      ),
    onSettled: () => invalidate("orders", "stock", "payments"),
  });
}

export function useAssignCourier(orderId: string) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: {
      phone: string;
      fee: { amount: number; currency: "XOF" | "EUR" | "USD" };
    }) =>
      unwrap(
        api.sales.PUT("/api/v1/orders/{order_id}/courier", {
          params: { path: { order_id: orderId } },
          body,
        }),
      ),
    onSettled: () => invalidate("orders"),
  });
}

export function useShipOrder(orderId: string) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: {
      carrier: string;
      tracking_code: string;
      tracking_url: string | null;
    }) =>
      unwrap(
        api.sales.PUT("/api/v1/orders/{order_id}/shipment", {
          params: { path: { order_id: orderId } },
          body,
        }),
      ),
    onSettled: () => invalidate("orders"),
  });
}

/** The courier hands the order over: `cash` when they took the money from the customer. */
export function useConfirmDelivery(token: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (cash: boolean) =>
      unwrap(
        api.sales.POST("/api/v1/public/deliveries/{token}/delivered", {
          params: { path: { token } },
          body: { cash },
        }),
      ),
    onSuccess: (data) =>
      client.setQueryData(["public", "courier", token], data),
  });
}

export function useSettleCourier(orderId: string) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.sales.POST("/api/v1/orders/{order_id}/courier/settled", {
          params: { path: { order_id: orderId } },
        }),
      ),
    onSettled: () => invalidate("orders"),
  });
}

export function usePayments(filters: {
  status?: SalePaymentStatus;
  cursor?: string;
}) {
  const key = useKey();
  return useQuery({
    queryKey: key("payments", "list", filters),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/payments", {
          params: { query: { limit: PAGE, ...filters } },
        }),
      ),
  });
}

/** The analysis screen: revenue, best and worst sellers over a period (default: the last 30 days). */
export function useAnalytics(range: { start?: string; end?: string }, enabled = true) {
  const key = useKey();
  return useQuery({
    enabled,
    queryKey: key("analytics", range),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/analytics", {
          params: { query: range },
        }),
      ),
  });
}

/** Month by month: revenue, VAT, charges and carts (Business plan, owner). */
export function useMonthlyReport(months: number) {
  const key = useKey();
  return useQuery({
    queryKey: key("analytics", "monthly", months),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(api.sales.GET("/api/v1/analytics/monthly", { params: { query: { months } } })),
  });
}

/** Customers by country and city, with the amount they spent (Business plan). */
export function useCustomerZones(range: { start?: string; end?: string }) {
  const key = useKey();
  return useQuery({
    queryKey: key("analytics", "customers", range),
    placeholderData: keepPreviousData,
    queryFn: () => unwrap(api.sales.GET("/api/v1/analytics/customers", { params: { query: range } })),
  });
}

export function useExpenses(range: { start?: string; end?: string }) {
  const key = useKey();
  return useQuery({
    queryKey: key("expenses", range),
    queryFn: () => unwrap(api.sales.GET("/api/v1/expenses", { params: { query: range } })),
  });
}

export function useRecordExpense() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: {
      spent_on: string;
      category: "rent" | "salaries" | "transport" | "marketing" | "utilities" | "taxes" | "other";
      label: string;
      amount_minor: number;
    }) => unwrap(api.sales.POST("/api/v1/expenses", { body })),
    onSettled: () => invalidate("expenses", "analytics"),
  });
}

export function useDeleteExpense() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(api.sales.DELETE("/api/v1/expenses/{expense_id}", { params: { path: { expense_id: id } } })),
    onSettled: () => invalidate("expenses", "analytics"),
  });
}

export function useSales(filters: {
  channel?: SalesChannel;
  customer_id?: string;
  cursor?: string;
}) {
  const key = useKey();
  return useQuery({
    queryKey: key("sales", "list", filters),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/sales", {
          params: { query: { limit: PAGE, ...filters } },
        }),
      ),
  });
}

/** The latest paid sales, followed every 15 s (the owner's notifications). */
export function useRecentSales(enabled = true) {
  const key = useKey();
  return useQuery({
    queryKey: key("sales", "recent"),
    enabled,
    refetchInterval: 15_000,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/sales", { params: { query: { limit: 10 } } }),
      ),
  });
}

/** The latest orders, followed every 15 s (the notification for owners and sellers: "a customer ordered"). */
export function useRecentOrders() {
  const key = useKey();
  return useQuery({
    queryKey: key("orders", "recent"),
    refetchInterval: 15_000,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/orders", { params: { query: { limit: 10 } } }),
      ),
  });
}

/** What the notifications page lists: the 100 latest orders and (owners) the 100 latest paid sales. */
export function useAllNotifications(owner: boolean) {
  const key = useKey();
  const orders = useQuery({
    queryKey: key("orders", "notifications"),
    refetchInterval: 30_000,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/orders", { params: { query: { limit: 100 } } }),
      ),
  });
  const sales = useQuery({
    queryKey: key("sales", "notifications"),
    enabled: owner,
    refetchInterval: 30_000,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/sales", { params: { query: { limit: 100 } } }),
      ),
  });
  return { orders, sales };
}

export interface ShopSaleInput {
  key: string;
  lines: {
    variant_id: string;
    quantity: number;
    unit_price?: { amount: number; currency: "XOF" | "EUR" | "USD" } | null;
  }[];
  phone: string;
  name: string;
  method: SalePaymentMethod;
  channel: SalesChannel;
  social_handle?: string | null;
  note?: string | null;
}

export function useRecordSale() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ key, ...body }: ShopSaleInput) =>
      unwrap(
        api.sales.POST("/api/v1/sales", {
          headers: { "Idempotency-Key": key },
          body,
        }),
      ),
    onSettled: () =>
      invalidate("sales", "orders", "payments", "customers", "stock"),
  });
}

/** A vendor rings up products and the customer pays by link or QR code (stock is held meanwhile). */
export function useStartCheckout() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({
      key,
      ...body
    }: Omit<ShopSaleInput, "method" | "delivery_option"> & {
      delivery?: { line: string; city: string } | null;
      delivery_option?: "standard" | "express";
      pay_on_delivery?: boolean;
      courier_phone?: string | null;
      email?: string | null;
      language?: "fr" | "en";
      courier_fee?: { amount: number; currency: "XOF" | "EUR" | "USD" } | null;
    }) =>
      unwrap(
        api.sales.POST("/api/v1/sales/checkout", {
          headers: { "Idempotency-Key": key },
          body: {
            delivery_option: "standard",
            pay_on_delivery: false,
            language: "fr",
            ...body,
          },
        }),
      ),
    onSettled: () => invalidate("orders", "stock"),
  });
}

// --- public pages (no sign-in) --------------------------------------------------------------------------
export function useStorefront(shopId: string, productId: string) {
  return useQuery({
    queryKey: ["public", "storefront", shopId, productId],
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/public/shops/{shop_id}/products/{product_id}", {
          params: { path: { shop_id: shopId, product_id: productId } },
        }),
      ),
    retry: false,
  });
}

export function useCatalog(shopId: string) {
  return useQuery({
    queryKey: ["public", "catalog", shopId],
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/public/shops/{shop_id}/catalog", {
          params: { path: { shop_id: shopId } },
        }),
      ),
    enabled: Boolean(shopId),
    retry: false,
  });
}

/** The shop that has this subdomain (public: the web app asks it when opened on `<slug>.example.com`). */
export function useShopBySlug(slug: string) {
  return useQuery({
    queryKey: ["public", "shop-by-slug", slug],
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/public/shops/by-slug/{slug}", {
          params: { path: { slug } },
        }),
      ),
    enabled: Boolean(slug),
    retry: false,
  });
}

export function usePlaceOrder(shopId: string) {
  return useMutation({
    mutationFn: ({
      key,
      ...body
    }: {
      key: string;
      variant_id?: string | null;
      quantity: number;
      lines?: { variant_id: string; quantity: number }[] | null;
      phone: string;
      name: string;
      channel: SalesChannel;
      social_handle?: string | null;
      campaign_id?: string | null;
      whatsapp_consent: boolean;
      delivery_option: "standard" | "express";
      pay_on_delivery: boolean;
      email?: string | null;
      language: "fr" | "en";
      delivery: {
        line: string;
        city: string;
        country?: string | null;
        landmark?: string | null;
      };
    }) =>
      unwrap(
        api.sales.POST("/api/v1/public/shops/{shop_id}/orders", {
          params: { path: { shop_id: shopId } },
          headers: { "Idempotency-Key": key },
          body,
        }),
      ),
  });
}

/** Polls while inventory answers (placed) and while a payment is in progress at the provider. */
export function usePublicOrder(token: string) {
  return useQuery({
    queryKey: ["public", "order", token],
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/public/orders/{token}", {
          params: { path: { token } },
        }),
      ),
    retry: false,
    refetchInterval: (q) => pollEvery(q.state.data),
  });
}

export function pollEvery(order: PublicOrder | undefined): number | false {
  if (!order) return false;
  if (order.status === "placed") return 1000;
  if (order.status === "awaiting_payment")
    return order.payment?.status === "pending" ? 2000 : 10000;
  return false;
}

export function useStartPayment(token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (method: SalePaymentMethod) =>
      unwrap(
        api.sales.POST("/api/v1/public/orders/{token}/payments", {
          params: { path: { token } },
          body: { method },
        }),
      ),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ["public", "order", token] }),
  });
}

export function useSandboxOutcome(paymentId: string, token: string) {
  return useMutation({
    mutationFn: (paid: boolean) =>
      unwrap(
        api.sales.POST("/api/v1/public/payments/{payment_id}/sandbox", {
          params: { path: { payment_id: paymentId } },
          body: { token, paid },
        }),
      ),
  });
}

export function useReceipt(token: string) {
  return useQuery({
    queryKey: ["public", "receipt", token],
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/public/receipts/{token}", {
          params: { path: { token } },
        }),
      ),
    retry: false,
  });
}

export const receiptPdfUrl = (token: string) =>
  `${config.apiBaseUrl}/api/v1/public/receipts/${encodeURIComponent(token)}/pdf`;

// --- WhatsApp news to the customers who agreed ----------------------------------------------------------
/** Owner: how many customers would receive an announcement (those who said yes). */
export function useNewsAudience(enabled: boolean) {
  const key = useKey();
  return useQuery({
    queryKey: key("customers", "news-audience"),
    enabled,
    queryFn: () => unwrap(api.sales.GET("/api/v1/whatsapp/news/audience", {})),
  });
}

/** Owner: announce a product to every customer who agreed; the key makes a retry or a double click harmless. */
export function useSendNews() {
  return useMutation({
    mutationFn: ({ key, productId }: { key: string; productId: string }) =>
      unwrap(
        api.sales.POST("/api/v1/whatsapp/news", {
          headers: { "Idempotency-Key": key },
          body: { product_id: productId },
        }),
      ),
  });
}

// --- the courier's page (payment on delivery) -----------------------------------------------------------
/** Follows the order while the customer has not paid: the courier sees the payment arrive. */
export function useCourierDelivery(token: string) {
  return useQuery({
    queryKey: ["public", "courier", token],
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/public/deliveries/{token}", {
          params: { path: { token } },
        }),
      ),
    retry: false,
    refetchInterval: (q) =>
      q.state.data?.status === "placed" ||
      q.state.data?.status === "awaiting_payment"
        ? 3000
        : false,
  });
}


// --- reviews ----------------------------------------------------------------------------------------------
/** The review page of a paid order (the link in the invitation email). */
export function useReviewForm(token: string) {
  return useQuery({
    queryKey: ["public", "review", token],
    retry: false,
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/public/orders/{token}/reviews", {
          params: { path: { token } },
        }),
      ),
  });
}

export function useSubmitReview(token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (v: { productId: string; rating: number; comment: string }) =>
      unwrap(
        api.sales.PUT("/api/v1/public/orders/{token}/reviews/{product_id}", {
          params: { path: { token, product_id: v.productId } },
          body: { rating: v.rating, comment: v.comment.trim() || null },
        }),
      ),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["public", "review", token] }),
  });
}

export function useSubmitShopReview(token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (v: { rating: number; comment: string }) =>
      unwrap(
        api.sales.PUT("/api/v1/public/orders/{token}/shop-review", {
          params: { path: { token } },
          body: { rating: v.rating, comment: v.comment.trim() || null },
        }),
      ),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["public", "review", token] }),
  });
}

/** What customers say about the shop itself, on its public catalogue. */
export function useShopPublicReviews(shopId: string) {
  return useQuery({
    queryKey: ["public", "shop-reviews", shopId],
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/public/shops/{shop_id}/reviews", {
          params: { path: { shop_id: shopId } },
        }),
      ),
  });
}

/** What customers say about a product, on its public page. */
export function useProductReviews(shopId: string, productId: string) {
  return useQuery({
    queryKey: ["public", "product-reviews", shopId, productId],
    queryFn: () =>
      unwrap(
        api.sales.GET(
          "/api/v1/public/shops/{shop_id}/products/{product_id}/reviews",
          { params: { path: { shop_id: shopId, product_id: productId } } },
        ),
      ),
  });
}

/** Back-office: the reviews of a product (hidden ones included). */
export function useShopReviews(productId?: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("reviews", productId ?? "all"),
    queryFn: () =>
      unwrap(
        api.sales.GET("/api/v1/reviews", {
          params: { query: { product_id: productId } },
        }),
      ),
  });
}

export function useHideReview() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (v: { id: string; hidden: boolean }) =>
      unwrap(
        api.sales.PATCH("/api/v1/reviews/{review_id}", {
          params: { path: { review_id: v.id } },
          body: { hidden: v.hidden },
        }),
      ),
    onSuccess: () => invalidate("reviews"),
  });
}

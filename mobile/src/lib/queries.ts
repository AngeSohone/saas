import { type Page, type Product, type Provider, type Supply, type SupplyStatus, unwrap, ifMatch } from "@gnango/api-client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";
import { useShop } from "@/lib/shop";

function useKey() {
  const shopId = useShop().current?.shop_id ?? "none";
  return (...parts: unknown[]) => [parts[0], shopId, ...parts.slice(1)];
}

export function useProducts(q: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("products", q),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(api.catalog.GET("/api/v1/products", { params: { query: { q: q || undefined, active: true, limit: 50 } } })) as Promise<
        Page<Product>
      >,
  });
}

export function useProduct(id: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("products", "one", id),
    queryFn: () => unwrap(api.catalog.GET("/api/v1/products/{product_id}", { params: { path: { product_id: id } } })),
  });
}

/** Product whose variant has this SKU, barcode or QR content; null when none. */
export async function lookupProduct(code: string): Promise<Product | null> {
  const { data, response } = await api.catalog.GET("/api/v1/products/lookup", { params: { query: { code } } });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`lookup failed: HTTP ${response.status}`);
  return data ?? null;
}

export function useProviderNames() {
  const key = useKey();
  const providers = useQuery({
    queryKey: key("providers", ""),
    staleTime: 60_000,
    queryFn: () =>
      unwrap(api.catalog.GET("/api/v1/providers", { params: { query: { limit: 200 } } })) as Promise<Page<Provider>>,
  });
  return new Map((providers.data?.items ?? []).map((p) => [p.id, p.name]));
}

export function useVariantStock(variantId: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("stock", "variant", variantId),
    queryFn: () => unwrap(api.inventory.GET("/api/v1/stock/{variant_id}", { params: { path: { variant_id: variantId } } })),
  });
}

export function useProvenance(variantId: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("stock", "provenance", variantId),
    queryFn: () =>
      unwrap(api.inventory.GET("/api/v1/stock/{variant_id}/provenance", { params: { path: { variant_id: variantId } } })),
  });
}

export function useLocations() {
  const key = useKey();
  return useQuery({
    queryKey: key("locations"),
    staleTime: 60_000,
    queryFn: () => unwrap(api.inventory.GET("/api/v1/locations")),
  });
}

const RECEIVABLE: SupplyStatus[] = ["ordered", "partially_received", "draft"];

/** Deliveries still expected, ordered ones first. */
export function useOpenSupplies() {
  const key = useKey();
  return useQuery({
    queryKey: key("supplies", "open"),
    queryFn: async () => {
      const pages = await Promise.all(
        RECEIVABLE.map(
          (status) =>
            unwrap(api.inventory.GET("/api/v1/supplies", { params: { query: { status, limit: 50 } } })) as Promise<Page<Supply>>,
        ),
      );
      return pages.flatMap((p) => p.items);
    },
  });
}

export function useSupply(id: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("supplies", "one", id),
    queryFn: () => unwrap(api.inventory.GET("/api/v1/supplies/{supply_id}", { params: { path: { supply_id: id } } })),
  });
}

export function useReceiveSupply(supply: Supply | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    /** `key` is the same for every retry of one reception: a double tap never receives twice. */
    mutationFn: ({ key, lines }: { key: string; lines?: { line_id: string; quantity: number }[] }) =>
      unwrap(
        api.inventory.POST("/api/v1/supplies/{supply_id}/receive", {
          params: { path: { supply_id: supply!.id } },
          headers: { "Idempotency-Key": key, ...ifMatch(supply!.version) },
          body: { lines: lines ?? null },
        }),
      ),
    onSettled: () =>
      Promise.all(["supplies", "stock", "products"].map((k) => queryClient.invalidateQueries({ queryKey: [k] }))),
  });
}

/** The shop's plan, its end date and options (owners; admins change it on the web console). */
export function useMySubscription(enabled: boolean) {
  const key = useKey();
  return useQuery({
    queryKey: key("subscription"),
    enabled,
    staleTime: 60_000,
    queryFn: () => unwrap(api.account.GET("/api/v1/shop/subscription")),
  });
}

/** Owner: the account the shop is paid on (SPI or Stripe, by market); waits for a Gnango check. */
export function useSubmitPayoutAccount() {
  const queryClient = useQueryClient();
  const key = useKey();
  return useMutation({
    mutationFn: ({ version, accountId }: { version: number; accountId: string }) =>
      unwrap(api.account.PUT("/api/v1/shop/payout-account", { headers: ifMatch(version), body: { account_id: accountId } })),
    onSuccess: (updated) => queryClient.setQueryData(key("subscription"), updated),
  });
}

import { type AdminShopCreate, type SuspensionReason, unwrap } from "@gnango/api-client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api";

/** Platform admins: every shop (no shop context, so keys are not scoped to the selected shop). */
export function useAdminShops(q: string) {
  return useQuery({
    queryKey: ["admin", "shops", q],
    placeholderData: keepPreviousData,
    queryFn: () => unwrap(api.account.GET("/api/v1/admin/shops", { params: { query: { q: q || undefined } } })),
  });
}

export function useAdminShop(shopId: string) {
  return useQuery({
    queryKey: ["admin", "shops", "one", shopId],
    queryFn: () => unwrap(api.account.GET("/api/v1/admin/shops/{shop_id}", { params: { path: { shop_id: shopId } } })),
  });
}

/** Countries a shop can open in, with the currency, VAT and payout provider each implies (server rules). */
export function useCountries() {
  return useQuery({
    queryKey: ["meta", "countries"],
    staleTime: Infinity,
    queryFn: () => unwrap(api.account.GET("/api/v1/meta/countries")),
  });
}

export function useOpenShop() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AdminShopCreate) => unwrap(api.account.POST("/api/v1/admin/shops", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["admin", "shops"] }),
  });
}

function useShopUpdated() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["admin", "shops"] }),
      queryClient.invalidateQueries({ queryKey: ["authz"] }),
    ]);
}

export function useSuspendShop(shopId: string) {
  const updated = useShopUpdated();
  return useMutation({
    mutationFn: (body: { reason: SuspensionReason; note?: string }) =>
      unwrap(api.account.POST("/api/v1/admin/shops/{shop_id}/suspension", { params: { path: { shop_id: shopId } }, body })),
    onSuccess: updated,
  });
}

export function useReinstateShop(shopId: string) {
  const updated = useShopUpdated();
  return useMutation({
    mutationFn: () =>
      unwrap(api.account.DELETE("/api/v1/admin/shops/{shop_id}/suspension", { params: { path: { shop_id: shopId } } })),
    onSuccess: updated,
  });
}

export const PAGE_SIZE = 10;

/** In-memory paging of a list, 10 rows per page (page is 0-based, clamped to the last page). */
export function pageOf<T>(items: T[] | undefined, page: number) {
  const total = items?.length ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const current = Math.min(page, pages - 1);
  const from = current * PAGE_SIZE;
  return { items: (items ?? []).slice(from, from + PAGE_SIZE), page: current, pages, total, from: from + 1, to: Math.min(from + PAGE_SIZE, total) };
}

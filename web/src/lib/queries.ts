import { useState } from "react";
import {
  type Campaign,
  type Category,
  type SocialChannel,
  type AdminShopCreate,
  type Integration,
  type AdminShop,
  type Plan,
  type PlanUpdate,
  type RecordPayment,
  type SuspensionReason,
  type SocialProvider,
  type SocialPost,
  type SocialPostInput,
  type SocialComment,
  type SocialSpace,
  type SubscriptionPatch,
  type IntegrationPatch,
  idempotencyKey,
  ifMatch,
  type Page,
  type Product,
  type ProductCreate,
  type ProductPatch,
  type Provider,
  type ProviderInput,
  type ShopPatch,
  type StockCount,
  type StockItem,
  type Supply,
  type SupplyInput,
  type SupplyStatus,
  unwrap,
  type VariantInput,
} from "@gnango/api-client";
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { api } from "@/api";
import { useShop } from "@/shop";

/** Every key starts with the shop id, so switching shops never shows another shop's cached data. */
export function useKey() {
  const { current } = useShop();
  return (...parts: unknown[]) => [current?.shop_id ?? "none", ...parts];
}

export function useInvalidate() {
  const queryClient = useQueryClient();
  const key = useKey();
  return (...prefixes: string[]) =>
    Promise.all(
      prefixes.map((p) => queryClient.invalidateQueries({ queryKey: key(p) })),
    );
}

// --- catalog ------------------------------------------------------------------------------------------------
export interface ProductFilters {
  q?: string;
  category_id?: string;
  provider_id?: string;
  active?: boolean;
  limit?: number;
  cursor?: string;
}

export function useProducts(filters: ProductFilters) {
  const key = useKey();
  return useQuery({
    queryKey: key("products", filters),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.catalog.GET("/api/v1/products", {
          params: { query: { limit: 50, ...filters } },
        }),
      ) as Promise<Page<Product>>,
  });
}

export function useProduct(id: string | undefined) {
  const key = useKey();
  return useQuery({
    queryKey: key("products", id),
    enabled: !!id,
    queryFn: () =>
      unwrap(
        api.catalog.GET("/api/v1/products/{product_id}", {
          params: { path: { product_id: id! } },
        }),
      ),
  });
}

export function useCreateProduct() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: ProductCreate) =>
      unwrap(api.catalog.POST("/api/v1/products", { body })),
    onSuccess: () => invalidate("products"),
  });
}

/** A sale on many products at once (the whole shop, a category); `discount: null` ends it. */
export function useSetDiscounts() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: {
      all_products: boolean;
      category_id?: string | null;
      discount: {
        percent: number;
        label?: string | null;
        starts_at?: string | null;
        ends_at?: string | null;
      } | null;
    }) => unwrap(api.catalog.PUT("/api/v1/products/discounts", { body })),
    onSuccess: () => invalidate("products"),
  });
}

export function useUpdateProduct(product: Product | undefined) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: ProductPatch) =>
      unwrap(
        api.catalog.PATCH("/api/v1/products/{product_id}", {
          params: { path: { product_id: product!.id } },
          headers: ifMatch(product!.version),
          body,
        }),
      ),
    onSettled: () => invalidate("products"),
  });
}

/** Upload photos (each re-encoded server-side), then add their URLs to the product in one PATCH. */
export function useAddProductPhotos(product: Product | undefined) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: async (files: File[]) => {
      const urls: string[] = [];
      for (const file of files) {
        const { url } = await unwrap(
          api.catalog.POST("/api/v1/products/photos", {
            body: file as unknown as string,
            bodySerializer: (body: unknown) => body as BodyInit,
            headers: { "Content-Type": file.type },
          }),
        );
        urls.push(url);
      }
      return unwrap(
        api.catalog.PATCH("/api/v1/products/{product_id}", {
          params: { path: { product_id: product!.id } },
          headers: ifMatch(product!.version),
          body: { images: [...product!.images, ...urls] },
        }),
      );
    },
    onSettled: () => invalidate("products"),
  });
}

/** Upload photos on their own (each re-encoded server-side): the form keeps their URLs until it is saved. */
export function useUploadPhotos() {
  return useMutation({
    mutationFn: async (files: File[]) => {
      const urls: string[] = [];
      for (const file of files) {
        const { url } = await unwrap(
          api.catalog.POST("/api/v1/products/photos", {
            body: file as unknown as string,
            bodySerializer: (body: unknown) => body as BodyInit,
            headers: { "Content-Type": file.type },
          }),
        );
        urls.push(url);
      }
      return urls;
    },
  });
}

/** Upload a clip on its own (checked server-side: MP4/MOV, 15 s, 40 MB); the form keeps the URL. */
export function useUploadVideo() {
  return useMutation({
    mutationFn: async (file: File) =>
      (
        await unwrap(
          api.catalog.POST("/api/v1/products/videos", {
            body: file as unknown as string,
            bodySerializer: (body: unknown) => body as BodyInit,
            headers: { "Content-Type": file.type },
          }),
        )
      ).url,
  });
}

/** Upload the product's clip (checked server-side: MP4/MOV, 15 s, 40 MB), then set it with a PATCH. */
export function useSetProductVideo(product: Product | undefined) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: async (file: File | null) => {
      let video: string | null = null;
      if (file) {
        const out = await unwrap(
          api.catalog.POST("/api/v1/products/videos", {
            body: file as unknown as string,
            bodySerializer: (body: unknown) => body as BodyInit,
            headers: { "Content-Type": file.type },
          }),
        );
        video = out.url;
      }
      return unwrap(
        api.catalog.PATCH("/api/v1/products/{product_id}", {
          params: { path: { product_id: product!.id } },
          headers: ifMatch(product!.version),
          body: { video },
        }),
      );
    },
    onSettled: () => invalidate("products"),
  });
}

export function useArchiveProduct(product: Product | undefined) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.catalog.DELETE("/api/v1/products/{product_id}", {
          params: { path: { product_id: product!.id } },
          headers: ifMatch(product!.version),
        }),
      ),
    onSettled: () => invalidate("products"),
  });
}

/** Save one new variant right away (the "Valider" button of a new variant card): returns the product, whose
 * variants carry the id of the one just created. */
export function useAddVariant(product: Product | undefined) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: VariantInput) =>
      unwrap(
        api.catalog.POST("/api/v1/products/{product_id}/variants", {
          params: { path: { product_id: product!.id } },
          headers: ifMatch(product!.version),
          body,
        }),
      ),
    onSettled: () => invalidate("products"),
  });
}

/** Replace the product's variants one by one (PUT existing, POST new); versions chain from each response. */
export function useSaveVariants(product: Product | undefined) {
  const invalidate = useInvalidate();
  return useMutation({
    // `version`: the product's current version, when it was changed just before (else the form's own)
    mutationFn: async ({
      variants,
      version: from,
    }: {
      variants: { id?: string; body: VariantInput }[];
      version?: number;
    }) => {
      let version = from ?? product!.version;
      for (const v of variants) {
        const result = v.id
          ? await unwrap(
              api.catalog.PUT(
                "/api/v1/products/{product_id}/variants/{variant_id}",
                {
                  params: {
                    path: { product_id: product!.id, variant_id: v.id },
                  },
                  headers: ifMatch(version),
                  body: v.body,
                },
              ),
            )
          : await unwrap(
              api.catalog.POST("/api/v1/products/{product_id}/variants", {
                params: { path: { product_id: product!.id } },
                headers: ifMatch(version),
                body: v.body,
              }),
            );
        version = result.version;
      }
      return version;
    },
    onSettled: () => invalidate("products"),
  });
}

/** The alert threshold (minimum stock) of variants, set from the supply form: one PUT per variant, product by
 * product (each answer carries the version the next call needs). Inventory follows through the catalog's events. */
export function useSetThresholds() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: async (changes: { productId: string; variantId: string; min_stock: number }[]) => {
      const byProduct = new Map<string, typeof changes>();
      for (const c of changes) byProduct.set(c.productId, [...(byProduct.get(c.productId) ?? []), c]);
      for (const [productId, list] of byProduct) {
        const product = await unwrap(
          api.catalog.GET("/api/v1/products/{product_id}", { params: { path: { product_id: productId } } }),
        );
        let version = product.version;
        for (const c of list) {
          const v = product.variants.find((x) => x.id === c.variantId);
          if (!v) continue;
          const result = await unwrap(
            api.catalog.PUT("/api/v1/products/{product_id}/variants/{variant_id}", {
              params: { path: { product_id: productId, variant_id: v.id } },
              headers: ifMatch(version),
              body: {
                sku: v.sku,
                barcode: v.barcode ?? null,
                qr_code: v.qr_code ?? null,
                attributes: v.attributes,
                prices: v.prices,
                min_stock: c.min_stock,
                active: v.active,
              },
            }),
          );
          version = result.version;
        }
      }
    },
    onSettled: () => Promise.all([invalidate("products"), invalidate("stock")]),
  });
}

export function useCategories() {
  const key = useKey();
  return useQuery({
    queryKey: key("categories"),
    staleTime: 60_000,
    queryFn: () => unwrap(api.catalog.GET("/api/v1/categories")),
  });
}

export function useCreateCategory() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: { name: string; parent_id?: string | null; product_type?: string | null }) =>
      unwrap(api.catalog.POST("/api/v1/categories", { body })),
    onSuccess: () => invalidate("categories"),
  });
}

export function useRenameCategory() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ category, name, product_type }: { category: Category; name: string; product_type?: string | null }) =>
      unwrap(
        api.catalog.PATCH("/api/v1/categories/{category_id}", {
          params: { path: { category_id: category.id } },
          headers: ifMatch(category.version),
          body: { name, product_type },
        }),
      ),
    onSettled: () => invalidate("categories"),
  });
}

export function useProviders(q?: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("providers", q ?? ""),
    staleTime: 30_000,
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.catalog.GET("/api/v1/providers", {
          params: { query: { q: q || undefined, limit: 200 } },
        }),
      ) as Promise<Page<Provider>>,
  });
}

/** id -> name, for showing provenance and supplies. */
export function useProviderNames() {
  const providers = useProviders();
  return new Map((providers.data?.items ?? []).map((p) => [p.id, p.name]));
}

export function useProvider(id: string | undefined) {
  const key = useKey();
  return useQuery({
    queryKey: key("providers", "one", id),
    enabled: !!id,
    queryFn: () =>
      unwrap(
        api.catalog.GET("/api/v1/providers/{provider_id}", {
          params: { path: { provider_id: id! } },
        }),
      ),
  });
}

export function useSaveProvider(provider?: Provider) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: Partial<ProviderInput> & { active?: boolean }) =>
      provider
        ? unwrap(
            api.catalog.PATCH("/api/v1/providers/{provider_id}", {
              params: { path: { provider_id: provider.id } },
              headers: ifMatch(provider.version),
              body,
            }),
          )
        : unwrap(
            api.catalog.POST("/api/v1/providers", {
              body: body as ProviderInput,
            }),
          ),
    onSettled: () => invalidate("providers"),
  });
}

/** QR label as an object URL (the image endpoint needs the bearer token, so <img src> cannot call it). */
export function useQrLabel(
  productId: string,
  variantId: string,
  version: number,
) {
  const key = useKey();
  return useQuery({
    queryKey: key("qr", productId, variantId, version),
    staleTime: Infinity,
    queryFn: async () => {
      const blob = await unwrap(
        api.catalog.GET(
          "/api/v1/products/{product_id}/variants/{variant_id}/qrcode",
          {
            params: {
              path: { product_id: productId, variant_id: variantId },
              query: { format: "svg", scale: 8 },
            },
            parseAs: "blob",
          },
        ),
      );
      return URL.createObjectURL(blob as Blob);
    },
  });
}

// --- inventory ----------------------------------------------------------------------------------------------
/** Units on hand per product category (same location / low-stock filters as the list). */
export function useStockByCategory(filters: {
  low_only?: boolean;
  location_id?: string;
}) {
  const key = useKey();
  return useQuery({
    queryKey: key("stock", "by-category", filters),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/stock/by-category", {
          params: { query: filters },
        }),
      ),
  });
}

/** What the shop spent on supplies each month (received supplies, fees and discount included). */
export function useSupplySpending(months: number) {
  const key = useKey();
  return useQuery({
    queryKey: key("supplies", "monthly", months),
    queryFn: () => unwrap(api.inventory.GET("/api/v1/supplies/monthly", { params: { query: { months } } })),
  });
}

export function useStock(filters: {
  low_only?: boolean;
  location_id?: string;
  category_id?: string;
  limit?: number;
  cursor?: string;
}) {
  const key = useKey();
  return useQuery({
    queryKey: key("stock", filters),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/stock", {
          params: { query: { limit: 200, ...filters } },
        }),
      ) as Promise<Page<StockItem>>,
  });
}

export function useVariantStock(variantId: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("stock", "variant", variantId),
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/stock/{variant_id}", {
          params: { path: { variant_id: variantId } },
        }),
      ),
  });
}

export function useAvailability(variantIds: string[]) {
  const key = useKey();
  return useQuery({
    queryKey: key("stock", "availability", variantIds),
    enabled: variantIds.length > 0,
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/stock/availability", {
          params: { query: { variant_id: variantIds } },
        }),
      ),
  });
}

export function useProvenance(variantId: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("stock", "provenance", variantId),
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/stock/{variant_id}/provenance", {
          params: { path: { variant_id: variantId } },
        }),
      ),
  });
}

export function useMovements(variantId?: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("stock", "movements", variantId ?? "all"),
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/stock/movements", {
          params: { query: { variant_id: variantId, limit: 50 } },
        }),
      ),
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

export function useCreateLocation() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (name: string) =>
      unwrap(api.inventory.POST("/api/v1/locations", { body: { name } })),
    onSuccess: () => invalidate("locations"),
  });
}

export function useAdjustStock() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({
      key,
      ...body
    }: {
      key: string;
      variant_id: string;
      quantity: number;
      reason: "adjustment" | "loss";
      note?: string;
      location_id?: string;
    }) =>
      unwrap(
        api.inventory.POST("/api/v1/stock/adjustments", {
          headers: { "Idempotency-Key": key },
          body,
        }),
      ),
    onSuccess: () => invalidate("stock"),
  });
}

export function useSupplies(filters: {
  status?: SupplyStatus;
  provider_id?: string;
  limit?: number;
  cursor?: string;
}) {
  const key = useKey();
  return useQuery({
    queryKey: key("supplies", filters),
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/supplies", {
          params: { query: { limit: 50, ...filters } },
        }),
      ) as Promise<Page<Supply>>,
  });
}

export function useSupply(id: string | undefined) {
  const key = useKey();
  return useQuery({
    queryKey: key("supplies", "one", id),
    enabled: !!id,
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/supplies/{supply_id}", {
          params: { path: { supply_id: id! } },
        }),
      ),
  });
}

export function useCreateSupply() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: SupplyInput) =>
      unwrap(api.inventory.POST("/api/v1/supplies", { body })),
    onSuccess: () => invalidate("supplies"),
  });
}

export function useSupplyAction(supply: Supply | undefined) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (action: "order" | "cancel") => {
      const options = {
        params: { path: { supply_id: supply!.id } },
        headers: ifMatch(supply!.version),
      };
      return unwrap(
        action === "order"
          ? api.inventory.POST("/api/v1/supplies/{supply_id}/order", options)
          : api.inventory.POST("/api/v1/supplies/{supply_id}/cancel", options),
      );
    },
    onSettled: () => invalidate("supplies"),
  });
}

export function useReceiveSupply(supply: Supply | undefined) {
  const invalidate = useInvalidate();
  return useMutation({
    /** `key` stays the same across retries of one reception, so a double tap never receives twice. */
    mutationFn: ({
      key,
      lines,
    }: {
      key: string;
      lines?: { line_id: string; quantity: number }[];
    }) =>
      unwrap(
        api.inventory.POST("/api/v1/supplies/{supply_id}/receive", {
          params: { path: { supply_id: supply!.id } },
          headers: { "Idempotency-Key": key, ...ifMatch(supply!.version) },
          body: { lines: lines ?? null },
        }),
      ),
    onSettled: () =>
      Promise.all([
        invalidate("supplies"),
        invalidate("stock"),
        invalidate("products"),
      ]),
  });
}

export { idempotencyKey };

// --- account ------------------------------------------------------------------------------------------------
export function useShopProfile(options: { enabled?: boolean } = {}) {
  const key = useKey();
  return useQuery({
    enabled: options.enabled ?? true,
    queryKey: key("shop"),
    queryFn: () => unwrap(api.account.GET("/api/v1/shop")),
  });
}

export function useUpdateShop() {
  const invalidate = useInvalidate();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ version, body }: { version: number; body: ShopPatch }) =>
      unwrap(
        api.account.PATCH("/api/v1/shop", { headers: ifMatch(version), body }),
      ),
    onSettled: () =>
      Promise.all([
        invalidate("shop"),
        queryClient.invalidateQueries({ queryKey: ["me"] }),
      ]),
  });
}

/** The shop's logo: the image goes through the catalogue's photo upload (resized, metadata removed), then the
 * shop profile points to it. `null` removes it. */
export function useSetShopLogo(shop: { version: number }) {
  const invalidate = useInvalidate();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (file: File | null) => {
      const none = {
        clear_free_delivery: false,
        clear_express: false,
        clear_logo: false,
        clear_paypal: false,
        clear_bank: false,
      };
      let body: ShopPatch = { ...none, clear_logo: true };
      if (file) {
        const { url } = await unwrap(
          api.catalog.POST("/api/v1/products/photos", {
            body: file as unknown as string,
            bodySerializer: (b: unknown) => b as BodyInit,
            headers: { "Content-Type": file.type },
          }),
        );
        body = { ...none, logo: url };
      }
      return unwrap(
        api.account.PATCH("/api/v1/shop", {
          headers: ifMatch(shop.version),
          body,
        }),
      );
    },
    onSettled: () =>
      Promise.all([
        invalidate("shop"),
        queryClient.invalidateQueries({ queryKey: ["me"] }),
      ]),
  });
}

export function useCreateShop() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      name: string;
      country: string;
      currency?: "XOF" | "EUR" | "USD";
    }) => unwrap(api.account.POST("/api/v1/shops", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["me"] }),
  });
}

export function useMembers(enabled = true) {
  const key = useKey();
  return useQuery({
    queryKey: key("members"),
    enabled,
    queryFn: () => unwrap(api.account.GET("/api/v1/members")),
  });
}

export function useChangeMember() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({
      userId,
      ...body
    }: {
      userId: string;
      role?: "owner" | "vendor";
      active?: boolean;
    }) =>
      unwrap(
        api.account.PATCH("/api/v1/members/{user_id}", {
          params: { path: { user_id: userId } },
          body,
        }),
      ),
    onSettled: () => invalidate("members"),
  });
}

export function useInvitations() {
  const key = useKey();
  return useQuery({
    queryKey: key("invitations"),
    queryFn: () => unwrap(api.account.GET("/api/v1/invitations")),
  });
}

export function useInvite() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: { email: string; role: "owner" | "vendor" }) =>
      unwrap(api.account.POST("/api/v1/invitations", { body })),
    onSuccess: () => invalidate("invitations"),
  });
}

export function useRevokeInvitation() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.account.DELETE("/api/v1/invitations/{invitation_id}", {
          params: { path: { invitation_id: id } },
        }),
      ),
    onSettled: () => invalidate("invitations"),
  });
}

/** The private portfolio: the API sends it only for a valid link token (404 unknown, 410 expired). */
export function usePortfolio(token: string) {
  return useQuery({
    queryKey: ["portfolio", token],
    queryFn: () => unwrap(api.account.GET("/api/v1/meta/portfolio", { params: { query: { token } } })),
    enabled: Boolean(token),
    retry: false,
    staleTime: Infinity,
  });
}

/** Admin: a link to the private portfolio, valid for 24 hours. */
export function useCreatePortfolioLink() {
  return useMutation({
    mutationFn: () => unwrap(api.account.POST("/api/v1/admin/portfolio-links")),
  });
}

// --- platform administration (Keycloak realm role admin) ---------------------------------------------------
export function useIntegrations() {
  return useQuery({
    queryKey: ["admin", "integrations"],
    queryFn: () => unwrap(api.account.GET("/api/v1/admin/integrations")),
  });
}

export function useIntegration(provider: string) {
  return useQuery({
    queryKey: ["admin", "integrations", provider],
    queryFn: () =>
      unwrap(
        api.account.GET("/api/v1/admin/integrations/{provider}", {
          params: { path: { provider } },
        }),
      ),
  });
}

export function useConfigureIntegration(integration: Integration | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: IntegrationPatch) =>
      unwrap(
        api.account.PATCH("/api/v1/admin/integrations/{provider}", {
          params: { path: { provider: integration!.provider } },
          // first configuration has no version to match
          headers:
            integration!.version > 0 ? ifMatch(integration!.version) : {},
          body,
        }),
      ),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ["admin", "integrations"] }),
  });
}

export type EarningsRange = { start: string; end: string; country: string };

/** What Gnango received from the shops, per country (VAT split), for the tax filings. */
export function useAdminEarnings(range: EarningsRange) {
  return useQuery({
    queryKey: ["admin", "earnings", range],
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.account.GET("/api/v1/admin/earnings", {
          params: {
            query: {
              start: range.start || undefined,
              end: range.end || undefined,
              country: range.country || undefined,
            },
          },
        }),
      ),
  });
}

/** The same lines as a CSV file (the browser saves it). */
export function useDownloadEarnings() {
  return useMutation({
    mutationFn: async (range: EarningsRange) => {
      const blob = await unwrap(
        api.account.GET("/api/v1/admin/earnings", {
          params: {
            query: {
              start: range.start || undefined,
              end: range.end || undefined,
              country: range.country || undefined,
              format: "csv",
            },
          },
          parseAs: "blob",
        }),
      );
      const url = URL.createObjectURL(blob as Blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `gnango-earnings-${range.start || "year"}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    },
  });
}

export function useAdminShops(q: string) {
  return useQuery({
    queryKey: ["admin", "shops", q],
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.account.GET("/api/v1/admin/shops", {
          params: { query: { q: q || undefined } },
        }),
      ),
  });
}

export function useAdminShop(shopId: string) {
  return useQuery({
    queryKey: ["admin", "shops", "one", shopId],
    queryFn: () =>
      unwrap(
        api.account.GET("/api/v1/admin/shops/{shop_id}", {
          params: { path: { shop_id: shopId } },
        }),
      ),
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

export function usePlans() {
  return useQuery({
    queryKey: ["admin", "plans"],
    staleTime: Infinity,
    queryFn: () => unwrap(api.account.GET("/api/v1/admin/plans")),
  });
}

export function useUpdatePlan(plan: Plan) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: PlanUpdate) =>
      unwrap(
        api.account.PUT("/api/v1/admin/plans/{plan}", {
          params: { path: { plan } },
          body,
        }),
      ),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["admin", "plans"] }),
  });
}

export function useOpenShop() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AdminShopCreate) =>
      unwrap(api.account.POST("/api/v1/admin/shops", { body })),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: ["admin", "shops"] }),
  });
}

export function useChangeSubscription(shop: AdminShop | undefined) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: SubscriptionPatch) =>
      unwrap(
        api.account.PATCH("/api/v1/admin/shops/{shop_id}/subscription", {
          params: { path: { shop_id: shop!.id } },
          headers: shop?.subscription ? ifMatch(shop.subscription.version) : {},
          body,
        }),
      ),
    onSuccess: (updated) =>
      queryClient.setQueryData(["admin", "shops", "one", updated.id], updated),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ["admin", "shops"] }),
  });
}

/** The shop's own plan and features (owners: settings page). */
export function useMySubscription(enabled = true) {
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
    mutationFn: ({
      version,
      accountId,
    }: {
      version: number;
      accountId: string;
    }) =>
      unwrap(
        api.account.PUT("/api/v1/shop/payout-account", {
          headers: ifMatch(version),
          body: { account_id: accountId },
        }),
      ),
    onSuccess: (updated) =>
      queryClient.setQueryData(key("subscription"), updated),
  });
}

/** Card payments: Gnango creates the shop's Stripe account and returns Stripe's form (identity, IBAN). */
export function useStartStripeOnboarding() {
  return useMutation({
    mutationFn: () =>
      unwrap(api.account.POST("/api/v1/shop/stripe/onboarding")),
    onSuccess: ({ url }) => window.location.assign(url),
  });
}

/** The owner connects their PayPal business account: PayPal's sign-up page, then back to the app. */
export function useStartPayPalConnect() {
  return useMutation({
    mutationFn: () => unwrap(api.account.POST("/api/v1/shop/paypal/connect")),
    onSuccess: ({ url }) => window.location.assign(url),
  });
}

/** Back from PayPal: payments are confirmed automatically once PayPal says the account is ready. */
export function useCheckPayPalConnect() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: () => unwrap(api.account.POST("/api/v1/shop/paypal/connect/check")),
    onSuccess: () => invalidate("shop", "shops"),
  });
}

export function useDisconnectPayPal() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: () => unwrap(api.account.DELETE("/api/v1/shop/paypal/connect")),
    onSuccess: () => invalidate("shop", "shops"),
  });
}

/** Back from Stripe's form: card payments turn on once Stripe says the account is ready. */
export function useCheckStripeOnboarding() {
  const queryClient = useQueryClient();
  const key = useKey();
  return useMutation({
    mutationFn: () =>
      unwrap(api.account.POST("/api/v1/shop/stripe/onboarding/check")),
    onSuccess: ({ subscription }) =>
      queryClient.setQueryData(key("subscription"), subscription),
  });
}

/** The owner opened the emailed link: the payout account is confirmed (public, the link is the proof). */
export function useConfirmPayoutAccount() {
  return useMutation({
    mutationFn: (token: string) =>
      unwrap(
        api.account.POST("/api/v1/meta/payout-confirmations/{token}", {
          params: { path: { token } },
        }),
      ),
  });
}

// --- billing ----------------------------------------------------------------------------------------------
/** Owner: plan, prices in the shop currency and payment history. */
export function useBilling(enabled = true) {
  const key = useKey();
  return useQuery({
    queryKey: key("billing"),
    enabled,
    queryFn: () => unwrap(api.account.GET("/api/v1/shop/billing")),
  });
}

/** The shop's access changed: plan, features, blocked or not. */
function useRefreshShopAccess() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ["authz"] }),
      queryClient.invalidateQueries({
        predicate: (q) =>
          ["billing", "subscription"].includes(String(q.queryKey[1])),
      }),
    ]);
}

export function useStartPayment() {
  return useMutation({
    mutationFn: (body: { plan: Plan; months: number }) =>
      unwrap(api.account.POST("/api/v1/shop/billing/payments", { body })),
  });
}

export function useSandboxOutcome(paymentId: string) {
  const refresh = useRefreshShopAccess();
  return useMutation({
    mutationFn: (paid: boolean) =>
      unwrap(
        api.account.POST("/api/v1/shop/billing/sandbox/{payment_id}", {
          params: { path: { payment_id: paymentId } },
          body: { paid },
        }),
      ),
    onSuccess: () => refresh(),
  });
}

export function useShopPayments(shopId: string) {
  return useQuery({
    queryKey: ["admin", "payments", shopId],
    queryFn: () =>
      unwrap(
        api.account.GET("/api/v1/admin/shops/{shop_id}/payments", {
          params: { path: { shop_id: shopId } },
        }),
      ),
  });
}

function useAdminShopUpdated() {
  const queryClient = useQueryClient();
  return (updated: AdminShop) => {
    queryClient.setQueryData(["admin", "shops", "one", updated.id], updated);
    void queryClient.invalidateQueries({ queryKey: ["admin", "shops"] });
    void queryClient.invalidateQueries({
      queryKey: ["admin", "payments", updated.id],
    });
  };
}

export function useSuspendShop(shopId: string) {
  const updated = useAdminShopUpdated();
  return useMutation({
    mutationFn: (body: { reason: SuspensionReason; note?: string }) =>
      unwrap(
        api.account.POST("/api/v1/admin/shops/{shop_id}/suspension", {
          params: { path: { shop_id: shopId } },
          body,
        }),
      ),
    onSuccess: updated,
  });
}

export function useRenameShop(shopId: string) {
  const updated = useAdminShopUpdated();
  return useMutation({
    mutationFn: (name: string) =>
      unwrap(
        api.account.PATCH("/api/v1/admin/shops/{shop_id}", {
          params: { path: { shop_id: shopId } },
          body: { name },
        }),
      ),
    onSuccess: updated,
  });
}

export function useSetProductTypes(shopId: string) {
  const updated = useAdminShopUpdated();
  return useMutation({
    mutationFn: (product_types: string[]) =>
      unwrap(
        api.account.PUT("/api/v1/admin/shops/{shop_id}/product-types", {
          params: { path: { shop_id: shopId } },
          body: { product_types },
        }),
      ),
    onSuccess: updated,
  });
}

export function useReinstateShop(shopId: string) {
  const updated = useAdminShopUpdated();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.account.DELETE("/api/v1/admin/shops/{shop_id}/suspension", {
          params: { path: { shop_id: shopId } },
        }),
      ),
    onSuccess: updated,
  });
}

export function useRecordPayment(shopId: string) {
  const updated = useAdminShopUpdated();
  return useMutation({
    mutationFn: (body: RecordPayment) =>
      unwrap(
        api.account.POST("/api/v1/admin/shops/{shop_id}/payments", {
          params: { path: { shop_id: shopId } },
          body,
        }),
      ),
    onSuccess: updated,
  });
}

// --- marketing: product posts on social shops ------------------------------------------------------------
/** The campaign prepared from a received supply (none yet: null). */
/** Where a campaign comes from: a reception (its received products) or one product (its own post). */
export type CampaignSource =
  | { kind: "supply"; supply: Supply }
  | { kind: "product"; productId: string; productVersion: number }
  | { kind: "catalog" };

/** marketing learns product edits through events (about a second later): poll until it caught up. */
const CATCH_UP_MS = 30_000;

/** True when a campaign still shows an older version of the product than the one on screen. */
export function behindProduct(
  campaign: Campaign | null | undefined,
  productVersion: number,
): boolean {
  return !!campaign?.items.some((i) => i.product_version < productVersion);
}

const sourceId = (s: CampaignSource) =>
  s.kind === "supply" ? s.supply.id : s.kind === "product" ? s.productId : "catalog";

export function useCampaign(source: CampaignSource, enabled: boolean) {
  const key = useKey();
  const version = source.kind === "product" ? source.productVersion : 0;
  // when the product on screen changed: reset the catch-up window
  const [since, setSince] = useState({ version, at: Date.now() });
  if (since.version !== version) setSince({ version, at: Date.now() });
  return useQuery({
    queryKey: key("campaigns", source.kind, sourceId(source)),
    enabled,
    // items show the products as they are now (photos, prices edited elsewhere): never reuse a stale copy
    refetchOnMount: "always",
    refetchInterval: (query) =>
      behindProduct(query.state.data, version) &&
      Date.now() - since.at < CATCH_UP_MS
        ? 1500
        : false,
    queryFn: async () => {
      const page = await unwrap(
        api.marketing.GET("/api/v1/campaigns", {
          params: {
            query:
              source.kind === "supply"
                ? { supply_id: source.supply.id }
                : source.kind === "product"
                  ? { product_id: source.productId }
                  : { catalog: true },
          },
        }),
      );
      return page.items[0] ?? null;
    },
  });
}

export function useShopChannels(enabled = true) {
  const key = useKey();
  return useQuery({
    queryKey: key("channels"),
    enabled,
    staleTime: 60_000,
    queryFn: () => unwrap(api.marketing.GET("/api/v1/shop/channels")),
  });
}

/** Owner: prepare the campaign of a supply received before marketing existed (idempotent). */
export function usePrepareCampaign(source: CampaignSource) {
  const queryClient = useQueryClient();
  const key = useKey();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.marketing.POST("/api/v1/campaigns", {
          body:
            source.kind === "supply"
              ? {
                  catalog: false,
                  supply_id: source.supply.id,
                  lines: source.supply.lines.map((l) => ({
                    variant_id: l.variant_id,
                    label: l.label,
                    quantity: l.quantity_received,
                  })),
                }
              : source.kind === "product"
                ? { product_id: source.productId, catalog: false }
                : { catalog: true },
        }),
      ),
    onSuccess: (campaign) =>
      queryClient.setQueryData(
        key("campaigns", source.kind, sourceId(source)),
        campaign,
      ),
  });
}

export function usePublishCampaign(campaign: Campaign | null | undefined) {
  const queryClient = useQueryClient();
  const key = useKey();
  return useMutation({
    mutationFn: (channels: SocialChannel[]) =>
      unwrap(
        api.marketing.POST("/api/v1/campaigns/{campaign_id}/publish", {
          params: { path: { campaign_id: campaign!.id } },
          headers: ifMatch(campaign!.version),
          body: { channels },
        }),
      ),
    onSuccess: (updated) =>
      queryClient.setQueryData(
        updated.product_id
          ? key("campaigns", "product", updated.product_id)
          : key("campaigns", "supply", updated.supply_id),
        updated,
      ),
    onError: () =>
      queryClient.invalidateQueries({ queryKey: key("campaigns") }),
  });
}

/** Admin: the shop's linked social accounts (Meta catalogue ids, TikTok Shop id). */
export function useAdminShopChannels(shopId: string) {
  return useQuery({
    queryKey: ["admin", "channels", shopId],
    queryFn: () =>
      unwrap(
        api.marketing.GET("/api/v1/admin/shops/{shop_id}/channels", {
          params: { path: { shop_id: shopId } },
        }),
      ),
  });
}

export function useLinkShopChannels(shopId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      facebook_catalog_id?: string;
      whatsapp_catalog_id?: string;
      tiktok_shop_id?: string;
      whatsapp_channel_id?: string;
      meta_access_token?: string;
      social_profiles?: Record<string, string>;
    }) =>
      unwrap(
        api.marketing.PUT("/api/v1/admin/shops/{shop_id}/channels", {
          params: { path: { shop_id: shopId } },
          body,
        }),
      ),
    onSuccess: (updated) =>
      queryClient.setQueryData(["admin", "channels", shopId], updated),
  });
}

/** Owner: the shop's own social accounts (catalogue ids, TikTok Shop id) and each channel's state. */
export function useOwnSocialAccounts(enabled = true) {
  const key = useKey();
  return useQuery({
    queryKey: key("social-accounts"),
    enabled,
    queryFn: () => unwrap(api.marketing.GET("/api/v1/shop/social-accounts")),
  });
}

/** Owner: the WhatsApp group (invite link) the shop tests its posts in; empty clears it. */
export function useSetWhatsAppGroup() {
  const after = useAfterSocialChange();
  return useMutation({
    mutationFn: (link: string) =>
      unwrap(
        api.marketing.PUT("/api/v1/shop/whatsapp-group", { body: { link } }),
      ),
    onSuccess: after,
  });
}

/** Step 1: where to send the browser to sign in with Facebook (Meta) or TikTok. */
export function useStartSocialLogin() {
  return useMutation({
    mutationFn: (provider: SocialProvider) =>
      unwrap(
        api.marketing.POST("/api/v1/shop/social-accounts/connect", {
          body: { provider },
        }),
      ),
  });
}

/** Step 2: the code the network returned: the accounts the owner administers (never a token). */
export function useCompleteSocialLogin() {
  return useMutation({
    mutationFn: (body: { code: string; state: string }) =>
      unwrap(
        api.marketing.POST("/api/v1/shop/social-accounts/connect/callback", {
          body,
        }),
      ),
  });
}

function useAfterSocialChange() {
  const key = useKey();
  const queryClient = useQueryClient();
  return (updated: unknown) => {
    queryClient.setQueryData(key("social-accounts"), updated);
    // the publish dialogs read the channel states
    void queryClient.invalidateQueries({ queryKey: key("channels") });
  };
}

/** Step 3: link one of those accounts (If-Match: the shop's social-accounts version). */
export function useLinkFromLogin() {
  const after = useAfterSocialChange();
  return useMutation({
    mutationFn: (v: {
      version: number;
      ticket: string;
      account_id: string;
      channels: SocialChannel[];
    }) =>
      unwrap(
        api.marketing.POST("/api/v1/shop/social-accounts/link", {
          headers: ifMatch(v.version),
          body: {
            ticket: v.ticket,
            account_id: v.account_id,
            channels: v.channels,
          },
        }),
      ),
    onSuccess: after,
  });
}

export function useUnlinkChannel() {
  const after = useAfterSocialChange();
  return useMutation({
    mutationFn: (v: { version: number; channel: SocialChannel }) =>
      unwrap(
        api.marketing.DELETE("/api/v1/shop/social-accounts/{channel}", {
          params: { path: { channel: v.channel } },
          headers: ifMatch(v.version),
        }),
      ),
    onSuccess: after,
  });
}

// --- stock operations: valuation, transfers, counts, supplier returns ------------------------------------
export function useValuation() {
  const key = useKey();
  return useQuery({
    queryKey: key("stock", "valuation"),
    queryFn: () => unwrap(api.inventory.GET("/api/v1/stock/valuation")),
  });
}

export function useTransfers(cursor?: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("transfers", cursor ?? ""),
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/transfers", {
          params: { query: { cursor, limit: 10 } },
        }),
      ),
  });
}

export function useCreateTransfer() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: {
      from_location_id: string;
      to_location_id: string;
      lines: { variant_id: string; quantity: number }[];
      note?: string | null;
    }) => unwrap(api.inventory.POST("/api/v1/transfers", { body })),
    onSettled: () => invalidate("transfers", "stock", "products"),
  });
}

export function useCounts(cursor?: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("counts", "list", cursor ?? ""),
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/stock-counts", {
          params: { query: { cursor, limit: 10 } },
        }),
      ),
  });
}

export function useCount(id: string) {
  const key = useKey();
  return useQuery({
    queryKey: key("counts", id),
    queryFn: () =>
      unwrap(
        api.inventory.GET("/api/v1/stock-counts/{count_id}", {
          params: { path: { count_id: id } },
        }),
      ),
  });
}

export function useStartCount() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: {
      location_id?: string | null;
      category_id?: string | null;
      name: string;
    }) => unwrap(api.inventory.POST("/api/v1/stock-counts", { body })),
    onSettled: () => invalidate("counts"),
  });
}

/** Counted quantities are saved as they are typed (no If-Match: several people may count at once). */
export function useEnterCounts(countId: string) {
  const queryClient = useQueryClient();
  const key = useKey();
  return useMutation({
    mutationFn: (lines: { variant_id: string; counted: number | null }[]) =>
      unwrap(
        api.inventory.PUT("/api/v1/stock-counts/{count_id}/lines", {
          params: { path: { count_id: countId } },
          body: { lines },
        }),
      ),
    onSuccess: (count) =>
      queryClient.setQueryData(key("counts", countId), count),
  });
}

export function useCountAction(count: StockCount | undefined) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (action: "validate" | "cancel") =>
      unwrap(
        api.inventory.POST(`/api/v1/stock-counts/{count_id}/${action}`, {
          params: { path: { count_id: count!.id } },
          headers: ifMatch(count!.version),
        }),
      ),
    onSettled: () => invalidate("counts", "stock", "products"),
  });
}

export function useReturnToProvider(supply: Supply | undefined) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: {
      lines: { line_id: string; quantity: number }[];
      reason?: string | null;
    }) =>
      unwrap(
        api.inventory.POST("/api/v1/supplies/{supply_id}/return", {
          params: { path: { supply_id: supply!.id } },
          headers: ifMatch(supply!.version),
          body,
        }),
      ),
    onSettled: () => invalidate("supplies", "stock", "products"),
  });
}

/**
 * Import categories, providers and products from a CSV or Excel file. Without `apply` it only plans (nothing
 * is written); `mapping` is the owner's header → field choice per kind.
 */
export function useImportCatalog() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (v: {
      file: File;
      apply: boolean;
      mapping?: Record<string, Record<string, string>>;
    }) =>
      unwrap(
        api.catalog.POST("/api/v1/imports", {
          params: {
            query: {
              filename: v.file.name,
              apply: v.apply,
              mapping: v.mapping ? JSON.stringify(v.mapping) : undefined,
            },
          },
          body: v.file as unknown as string,
          bodySerializer: (body: unknown) => body as BodyInit,
          headers: { "Content-Type": "application/octet-stream" },
        }),
      ),
    onSuccess: (plan) => {
      if (plan.applied) void invalidate("products", "categories", "providers");
    },
  });
}


// -- the owner's social space: posts and comments on their own Page / Instagram account ----------------------

/** Which networks the owner can post on (their Page, and the Instagram account behind it). */
export function useSocialSpace(enabled = true) {
  const key = useKey();
  return useQuery({
    queryKey: key("social-space"),
    enabled,
    queryFn: () => unwrap(api.marketing.GET("/api/v1/social/space")),
  });
}

/** Step 3 of the Page sign-in: the Page the owner chose among those the network listed. */
export function useLinkPage() {
  const key = useKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { ticket: string; account_id: string }) =>
      unwrap(api.marketing.POST("/api/v1/social/page/link", { body })),
    onSuccess: (space: SocialSpace) => {
      queryClient.setQueryData(key("social-space"), space);
      void queryClient.invalidateQueries({ queryKey: key("social-comments") });
    },
  });
}

export function useDisconnectPage() {
  const key = useKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.marketing.DELETE("/api/v1/social/page")),
    onSuccess: (space: SocialSpace) => {
      queryClient.setQueryData(key("social-space"), space);
      void queryClient.invalidateQueries({ queryKey: key("social-comments") });
    },
  });
}

export function useSocialPosts(enabled = true) {
  const key = useKey();
  return useQuery({
    queryKey: key("social-posts"),
    enabled,
    // scheduled posts leave on their own: the list follows them
    refetchInterval: 60_000,
    queryFn: () =>
      unwrap(api.marketing.GET("/api/v1/social/posts")) as Promise<
        SocialPost[]
      >,
  });
}

export function useSavePost() {
  const key = useKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (v: { id?: string; body: SocialPostInput }) =>
      v.id
        ? unwrap(
            api.marketing.PUT("/api/v1/social/posts/{post_id}", {
              params: { path: { post_id: v.id } },
              body: v.body,
            }),
          )
        : unwrap(api.marketing.POST("/api/v1/social/posts", { body: v.body })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: key("social-posts") });
      void queryClient.invalidateQueries({ queryKey: key("social-comments") });
    },
  });
}

export function useDeletePost() {
  const key = useKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.marketing.DELETE("/api/v1/social/posts/{post_id}", {
          params: { path: { post_id: id } },
        }),
      ),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: key("social-posts") }),
  });
}

export function useSocialComments(enabled = true) {
  const key = useKey();
  return useQuery({
    queryKey: key("social-comments"),
    enabled,
    refetchInterval: 90_000,
    queryFn: () =>
      unwrap(api.marketing.GET("/api/v1/social/comments")) as Promise<
        SocialComment[]
      >,
  });
}

export function useReplyToComment() {
  const key = useKey();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { network: string; comment_id: string; text: string }) =>
      unwrap(api.marketing.POST("/api/v1/social/comments/reply", { body })),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: key("social-comments") }),
  });
}

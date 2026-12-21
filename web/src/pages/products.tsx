import { formatMoney, type Product } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { Check, Eye, EyeOff, FileUp, Megaphone, Plus, Search } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { PAGE_SIZE, Pagination, serverPagination, useCursorPager, usePaged } from "@/components/pagination";
import { Badge, Button, EmptyState, ErrorBanner, Input, PageHeader, Select, Spinner, Table, Td, Th } from "@/components/ui";
import { locale } from "@/i18n";
import { useCategories, useProducts, useProviderNames, useProviders, useUpdateProduct } from "@/lib/queries";
import { useToast } from "@/components/toast";
import { BulkSale } from "@/components/bulk-sale";
import { CatalogShare } from "@/components/catalog-share";
import { CatalogSocialCard } from "@/components/social-publish";
import { useDebounced } from "@/lib/use-debounced";
import { variantName } from "@/lib/utils";
import { useShop } from "@/shop";

export function basePrice(product: Product, currency: string | undefined) {
  const variant = product.variants[0];
  return variant?.prices.find((p) => p.currency === currency) ?? variant?.prices[0];
}

/** Draft / published on the public catalogue, with the button to switch (the payment link works either way). */
function CatalogueCell({ product }: { product: Product }) {
  const { t } = useTranslation();
  const toast = useToast();
  const shop = useShop();
  const update = useUpdateProduct(product);
  const [celebrate, setCelebrate] = useState(false); // the badge animates for a moment after publishing
  if (!product.active) return <Badge>{t("products.archived")}</Badge>;
  const next = !product.published;
  const sellable = product.variants.some((v) => v.active);
  return (
    <div className="flex items-center gap-2">
      <span className={celebrate && product.published ? "gn-published" : "inline-flex"}>
        <Badge tone={product.published ? "brand" : "warning"}>
          {celebrate && product.published && <Check className="mr-1 size-3" aria-hidden />}
          {product.published ? t("products.published") : t("products.draft")}
        </Badge>
      </span>
      {shop.can("catalog.write") && (
        <Button
          size="sm"
          variant={next ? "primary" : "ghost"}
          loading={update.isPending}
          disabled={next && !sellable}
          title={next && !sellable ? t("products.noActiveVariant") : undefined}
          onClick={() =>
            update.mutate(
              { published: next },
              {
                onSuccess: () => {
                  toast(t(next ? "products.publishedToast" : "products.unpublishedToast"));
                  if (next) {
                    setCelebrate(true);
                    window.setTimeout(() => setCelebrate(false), 2500);
                  }
                },
              },
            )
          }
        >
          {next ? <Eye className="size-4" aria-hidden /> : <EyeOff className="size-4" aria-hidden />}
          {t(next ? "products.publish" : "products.unpublish")}
        </Button>
      )}
    </div>
  );
}

/** The names of the variants (the customer's choices), under the product's name in the catalogue. */
function VariantNames({ product }: { product: Product }) {
  const names = product.variants
    .filter((v) => v.active && (v.title?.trim() || Object.keys(v.attributes).length > 0))
    .map(variantName);
  if (names.length === 0) return null;
  return (
    <span className="mt-0.5 block text-xs text-muted">
      {names.slice(0, 3).join(" · ")}
      {names.length > 3 && ` +${names.length - 3}`}
    </span>
  );
}

export function ProductsPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const [q, setQ] = useState("");
  const [publishing, setPublishing] = useState(false);
  const [categoryId, setCategoryId] = useState("");
  const [providerId, setProviderId] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const query = useDebounced(q.trim());
  const filters = {
    q: query || undefined,
    category_id: categoryId || undefined,
    provider_id: providerId || undefined,
    active: showArchived ? undefined : true,
  };
  const pager = useCursorPager(filters);
  // a text search is ranked (no cursor): fetch the best 50 and page them here
  const products = useProducts({ ...filters, limit: query ? 50 : PAGE_SIZE, cursor: query ? undefined : pager.cursor });
  const local = usePaged(query ? products.data?.items : undefined, filters);
  const rows = query ? local.items : (products.data?.items ?? []);
  const pagination = query ? local.pagination : serverPagination(pager, products.data, products.isPlaceholderData);
  const categories = useCategories();
  const providers = useProviders();
  const providerNames = useProviderNames();
  const categoryNames = new Map((categories.data ?? []).map((c) => [c.id, c.name]));

  return (
    <>
      <PageHeader
        title={t("products.title")}
        actions={
          <>
            <CatalogShare />
            {shop.can("marketing.campaigns.publish") && (
              <Button variant="secondary" onClick={() => setPublishing((v) => !v)}>
                <Megaphone className="size-4" aria-hidden />
                {t("products.publishCatalog")}
              </Button>
            )}
            {shop.can("catalog.write") && (
            <>
              <BulkSale />
              <Link to="/products/import">
                <Button variant="secondary">
                  <FileUp className="size-4" aria-hidden />
                  {t("import.open")}
                </Button>
              </Link>
              <Link to="/products/new">
                <Button>
                  <Plus className="size-4" aria-hidden />
                  {t("products.new")}
                </Button>
              </Link>
            </>
            )}
          </>
        }
      />
      {publishing && <CatalogSocialCard />}
      <div className="mb-4 grid gap-3 md:grid-cols-[1fr_12rem_12rem_auto]">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-3.5 size-4 text-muted" aria-hidden />
          <Input
            type="search"
            aria-label={t("common.search")}
            placeholder={t("products.searchPlaceholder")}
            className="pl-9"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
        <Select aria-label={t("products.category")} value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
          <option value="">{t("products.filterAllCategories")}</option>
          {categories.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </Select>
        <Select aria-label={t("products.provider")} value={providerId} onChange={(e) => setProviderId(e.target.value)}>
          <option value="">{t("products.filterAllProviders")}</option>
          {providers.data?.items.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </Select>
        <label className="flex items-center gap-2 text-sm text-muted">
          <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
          {t("products.archived")}
        </label>
      </div>
      <ErrorBanner error={products.error} onRetry={() => void products.refetch()} />
      {products.isLoading ? (
        <Spinner />
      ) : !rows.length && pagination.page === 1 ? (
        <EmptyState>{query ? t("common.noResults") : t("products.empty")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("common.name")}</Th>
              <Th className="hidden md:table-cell">{t("products.category")}</Th>
              <Th className="hidden md:table-cell">{t("products.provider")}</Th>
              <Th>{t("products.variants")}</Th>
              <Th className="text-right">{t("products.price")}</Th>
              <Th>{t("products.catalogue")}</Th>
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.id} className="hover:bg-canvas">
                <Td>
                  <Link to="/products/$productId" params={{ productId: p.id }} className="font-medium text-brand-dark hover:underline">
                    {p.name}
                  </Link>
                  {p.brand && <span className="block text-xs text-muted">{p.brand}</span>}
                  <VariantNames product={p} />
                </Td>
                <Td className="hidden md:table-cell">{p.category_id ? categoryNames.get(p.category_id) : "—"}</Td>
                <Td className="hidden md:table-cell">{p.provider_id ? providerNames.get(p.provider_id) ?? "…" : "—"}</Td>
                <Td>{p.variants.length}</Td>
                <Td className="text-right tabular-nums">
                  {formatMoney(basePrice(p, shop.current?.currency) as never, locale())}
                </Td>
                <Td>
                  <CatalogueCell product={p} />
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination {...pagination} />
    </>
  );
}

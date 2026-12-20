import { formatMoney, type Product, type Variant } from "@gnango/api-client";
import { Link, useNavigate } from "@tanstack/react-router";
import { Pencil, Printer, RotateCcw, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { ProductPhotos } from "@/components/product-photos";
import { ProductReviewsAdmin } from "@/components/product-reviews-admin";
import { ProductVideo } from "@/components/product-video";
import { ProductSocialCard } from "@/components/social-publish";
import { useToast } from "@/components/toast";
import { Badge, Button, Card, CardTitle, ErrorBanner, PageHeader, Spinner, Table, Td, Th } from "@/components/ui";
import { locale } from "@/i18n";
import {
  useArchiveProduct,
  useUpdateProduct,
  useCategories,
  useLocations,
  useProduct,
  useProvenance,
  useProviderNames,
  useQrLabel,
  useVariantStock,
} from "@/lib/queries";
import { formatDate, variantLabel } from "@/lib/utils";
import { ProductPayLink } from "@/components/product-pay-link";
import { useShop } from "@/shop";

export function ProductDetailPage({ productId }: { productId: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const toast = useToast();
  const shop = useShop();
  const product = useProduct(productId);
  const archive = useArchiveProduct(product.data);
  const restore = useUpdateProduct(product.data);
  const categories = useCategories();
  const providerNames = useProviderNames();

  if (product.isLoading) return <Spinner />;
  if (!product.data) return <ErrorBanner error={product.error} onRetry={() => void product.refetch()} />;
  const p = product.data;
  const category = categories.data?.find((c) => c.id === p.category_id);

  return (
    <>
      <PageHeader
        title={p.name}
        subtitle={[p.brand, category?.name, t(`products.units.${p.unit}`)].filter(Boolean).join(" · ")}
        actions={
          shop.can("catalog.write") && (
            <>
              <Link to="/products/$productId/edit" params={{ productId: p.id }}>
                <Button variant="secondary">
                  <Pencil className="size-4" aria-hidden />
                  {t("common.edit")}
                </Button>
              </Link>
              {p.active && (
                <Button
                  variant="ghost"
                  loading={archive.isPending}
                  onClick={() => {
                    if (!confirm(t("products.archiveConfirm"))) return;
                    archive.mutate(undefined, {
                      onSuccess: () => {
                        toast(t("products.deleted"));
                        void navigate({ to: "/products" });
                      },
                    });
                  }}
                >
                  <Trash2 className="size-4" aria-hidden />
                  {t("common.delete")}
                </Button>
              )}
              {!p.active && (
                <Button
                  variant="secondary"
                  loading={restore.isPending}
                  onClick={() => restore.mutate({ active: true }, { onSuccess: () => toast(t("products.restored")) })}
                >
                  <RotateCcw className="size-4" aria-hidden />
                  {t("products.restore")}
                </Button>
              )}
            </>
          )
        }
      />
      <ErrorBanner error={archive.error} />
      <div className="mb-6 flex flex-wrap gap-3 text-sm">
        {!p.active && <Badge tone="warning">{t("products.archived")}</Badge>}
        <span className="text-muted">{t("products.provider")} :</span>
        {p.provider_id ? (
          <Link to="/providers/$providerId" params={{ providerId: p.provider_id }} className="font-medium text-brand-dark hover:underline">
            {providerNames.get(p.provider_id) ?? "…"}
          </Link>
        ) : (
          <span>{t("common.none")}</span>
        )}
      </div>
      {p.description && <p className="mb-6 max-w-3xl whitespace-pre-line text-muted">{p.description}</p>}
      <div className="flex flex-col gap-6">
        <ProductPhotos product={p} />
        <ProductVideo product={p} />
        {p.active && (
          <ProductPayLink productId={p.id} name={p.name} variants={p.variants.filter((v) => v.active)} />
        )}
        <ProductSocialCard product={p} />
        <ProductReviewsAdmin productId={p.id} />
        {p.variants.map((v) => (
          <VariantCard key={v.id} product={p} variant={v} providerNames={providerNames} />
        ))}
      </div>
    </>
  );
}

function VariantCard({ product, variant, providerNames }: { product: Product; variant: Variant; providerNames: Map<string, string> }) {
  const { t } = useTranslation();
  const shop = useShop();
  const label = variantLabel(product.name, variant.attributes, variant.title);
  const showCost = shop.can("catalog.cost.read");

  return (
    <Card>
      <CardTitle action={!variant.active && <Badge>{t("common.inactive")}</Badge>}>{label}</CardTitle>
      <div className="grid gap-6 lg:grid-cols-[1fr_14rem]">
        <div className="flex flex-col gap-6">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm md:grid-cols-3">
            <Info term={t("products.sku")} value={<code>{variant.sku}</code>} />
            <Info term={t("products.price")} value={variant.prices.map((m) => formatMoney(m, locale())).join(" / ")} />
            {showCost && <Info term={t("products.costPrice")} value={formatMoney(variant.cost_price ?? null, locale())} />}
            <Info term={t("products.barcode")} value={variant.barcode ?? "—"} />
            <Info term={t("products.qrCode")} value={<span className="break-all">{variant.qr_code ?? "—"}</span>} />
            <Info term={t("products.minStock")} value={variant.min_stock} />
          </dl>
          <VariantStock variantId={variant.id} />
          <VariantProvenance variantId={variant.id} providerNames={providerNames} showCost={showCost} />
        </div>
        <QrLabel product={product} variant={variant} label={label} />
      </div>
    </Card>
  );
}

function Info({ term, value }: { term: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-muted">{term}</dt>
      <dd className="mt-0.5 font-medium">{value}</dd>
    </div>
  );
}

function VariantStock({ variantId }: { variantId: string }) {
  const { t } = useTranslation();
  const stock = useVariantStock(variantId);
  const locations = useLocations();
  const names = new Map((locations.data ?? []).map((l) => [l.id, l.name]));
  if (stock.isLoading) return <Spinner />;
  const items = stock.data?.locations ?? [];
  return (
    <section>
      <h3 className="mb-2 font-medium">
        {t("products.stockTitle")} <span className="text-muted">· {t("stock.available")} : {stock.data?.available ?? 0}</span>
      </h3>
      {items.length === 0 ? (
        <p className="text-sm text-muted">{t("stock.empty")}</p>
      ) : (
        <ul className="flex flex-wrap gap-2 text-sm">
          {items.map((i) => (
            <li key={i.id} className="rounded-md bg-canvas px-3 py-1.5">
              {names.get(i.location_id) ?? "…"} : <strong>{i.available}</strong>
              {i.low && <Badge tone="danger">{t("dashboard.lowStock")}</Badge>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** "Where did it come from": deliveries per provider, from inventory's reception history. */
function VariantProvenance({ variantId, providerNames, showCost }: { variantId: string; providerNames: Map<string, string>; showCost: boolean }) {
  const { t } = useTranslation();
  const provenance = useProvenance(variantId);
  if (provenance.isLoading) return <Spinner />;
  const rows = provenance.data ?? [];
  return (
    <section>
      <h3 className="mb-2 font-medium">{t("products.provenanceTitle")}</h3>
      {rows.length === 0 ? (
        <p className="text-sm text-muted">{t("products.provenanceEmpty")}</p>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("supplies.provider")}</Th>
              <Th className="text-right">{t("products.received")}</Th>
              <Th className="text-right">{t("products.deliveries")}</Th>
              <Th>{t("products.lastDelivery")}</Th>
              {showCost && <Th className="text-right">{t("products.lastCost")}</Th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.provider_id ?? "none"}>
                <Td>
                  {r.provider_id ? (
                    <Link to="/providers/$providerId" params={{ providerId: r.provider_id }} className="text-brand-dark hover:underline">
                      {providerNames.get(r.provider_id) ?? "…"}
                    </Link>
                  ) : (
                    <span className="text-muted">{t("products.provenanceUnknown")}</span>
                  )}
                </Td>
                <Td className="text-right tabular-nums">{r.quantity_received}</Td>
                <Td className="text-right tabular-nums">{r.receptions}</Td>
                <Td>{formatDate(r.last_received_at, locale())}</Td>
                {showCost && <Td className="text-right tabular-nums">{formatMoney(r.last_unit_cost ?? null, locale())}</Td>}
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </section>
  );
}

function QrLabel({ product, variant, label }: { product: Product; variant: Variant; label: string }) {
  const { t } = useTranslation();
  const qr = useQrLabel(product.id, variant.id, product.version);
  const price = variant.prices[0];

  const print = () => {
    if (!qr.data) return;
    const w = window.open("", "_blank", "width=420,height=520");
    if (!w) return;
    w.document.write(`<!doctype html><title>${label}</title>
      <style>body{font-family:system-ui;text-align:center;margin:16px}img{width:220px}p{margin:4px 0}</style>
      <img src="${qr.data}" alt=""><p><strong>${label.replace(/</g, "&lt;")}</strong></p>
      <p>${variant.sku}</p><p>${price ? formatMoney(price, locale()) : ""}</p>
      <script>window.onload=()=>{window.print()}</script>`);
    w.document.close();
  };

  return (
    <figure className="flex flex-col items-center gap-2 rounded-md border border-line p-3 text-center">
      <figcaption className="text-sm font-medium">{t("products.label")}</figcaption>
      {qr.data ? <img src={qr.data} alt={`QR ${variant.qr_code ?? variant.sku}`} className="size-40" /> : <Spinner />}
      <code className="text-xs text-muted">{variant.qr_code ?? variant.sku}</code>
      <Button size="sm" variant="secondary" onClick={print} disabled={!qr.data}>
        <Printer className="size-4" aria-hidden />
        {t("products.printLabel")}
      </Button>
    </figure>
  );
}

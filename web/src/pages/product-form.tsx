import {
  amountToInput,
  type Currency,
  isApiError,
  parseAmount,
  type Product,
  type Unit,
  type VariantInput,
} from "@gnango/api-client";
import { useNavigate } from "@tanstack/react-router";
import { Copy, Plus, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { VariantGenerator } from "@/components/variant-generator";
import { Button, Card, CardTitle, ErrorBanner, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui";
import {
  useCategories,
  useCreateProduct,
  useProduct,
  useProviders,
  useSaveVariants,
  useUpdateProduct,
} from "@/lib/queries";
import { attributesKey, guessType } from "@/lib/product-types";
import { formatAttributes, parseAttributes } from "@/lib/utils";
import { useShop } from "@/shop";

const UNITS: Unit[] = ["piece", "kg", "l", "m", "pack"];

interface VariantDraft {
  id?: string;
  sku: string;
  barcode: string;
  qr_code: string;
  attributes: string;
  price: string;
  otherPrices: { amount: number; currency: Currency }[];
  min_stock: string;
  active: boolean;
}

const emptyVariant = (): VariantDraft => ({
  sku: "", barcode: "", qr_code: "", attributes: "", price: "", otherPrices: [], min_stock: "0", active: true,
});

function draftsOf(product: Product, currency: Currency): VariantDraft[] {
  return product.variants.map((v) => {
    const own = v.prices.find((p) => p.currency === currency);
    return {
      id: v.id,
      sku: v.sku,
      barcode: v.barcode ?? "",
      qr_code: v.qr_code ?? "",
      attributes: formatAttributes(v.attributes),
      price: amountToInput(own?.amount, currency),
      otherPrices: v.prices.filter((p) => p.currency !== currency) as VariantDraft["otherPrices"],
      min_stock: String(v.min_stock),
      active: v.active,
    };
  });
}

export function ProductFormPage({ productId }: { productId?: string }) {
  const existing = useProduct(productId);
  if (productId && existing.isLoading) return <Spinner />;
  if (productId && existing.error) return <ErrorBanner error={existing.error} onRetry={() => void existing.refetch()} />;
  return <ProductForm key={existing.data?.version ?? "new"} product={existing.data} />;
}

function ProductForm({ product }: { product?: Product }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const toast = useToast();
  const shop = useShop();
  const currency = (shop.current?.currency ?? "XOF") as Currency;
  const categories = useCategories();
  const providers = useProviders();
  const create = useCreateProduct();
  const update = useUpdateProduct(product);
  const saveVariants = useSaveVariants(product);

  const [name, setName] = useState(product?.name ?? "");
  const [categoryId, setCategoryId] = useState(product?.category_id ?? "");
  const [providerId, setProviderId] = useState(product?.provider_id ?? "");
  const [brand, setBrand] = useState(product?.brand ?? "");
  const [description, setDescription] = useState(product?.description ?? "");
  const [unit, setUnit] = useState<Unit>(product?.unit ?? "piece");
  const [taxRate, setTaxRate] = useState(product?.tax_rate ?? "");
  // the product's price: every variant sells at it unless it has a price of its own
  const [basePrice, setBasePrice] = useState(() => (product ? draftsOf(product, currency)[0]?.price ?? "" : ""));
  const [variants, setVariants] = useState<VariantDraft[]>(() =>
    product
      ? draftsOf(product, currency).map((v) => (v.price === basePrice ? { ...v, price: "" } : v))
      : [emptyVariant()],
  );
  const [baseError, setBaseError] = useState<string>();
  // the category the owner picks says which variant options to offer (size and colour for clothing…)
  const categoryType = categories.data?.find((c) => c.id === categoryId)?.product_type ?? null;
  const [priceErrors, setPriceErrors] = useState<Record<number, string>>({});

  const setVariant = (index: number, patch: Partial<VariantDraft>) =>
    setVariants((all) => all.map((v, i) => (i === index ? { ...v, ...patch } : v)));

  /** One new variant per combination not on the product yet; the empty starter row makes room for them. */
  const generate = (combos: Record<string, string>[], price: string) =>
    setVariants((all) => {
      const blank = (v: VariantDraft) => !v.id && !v.attributes.trim() && !v.price.trim() && !v.sku.trim();
      const kept = all.filter((v) => !blank(v));
      const have = new Set(kept.map((v) => attributesKey(parseAttributes(v.attributes))));
      const fresh = combos
        .filter((c) => !have.has(attributesKey(c)))
        .map((c) => ({ ...emptyVariant(), attributes: formatAttributes(c), price }));
      return [...kept, ...fresh];
    });

  const toInput = (v: VariantDraft): VariantInput => {
    const own = parseAmount(v.price.trim() ? v.price : basePrice, currency);
    return {
      sku: v.sku.trim() || null,
      barcode: v.barcode.trim() || null,
      qr_code: v.qr_code.trim() || null,
      attributes: parseAttributes(v.attributes),
      prices: [{ amount: own ?? 0, currency }, ...v.otherPrices],
      min_stock: Number(v.min_stock) || 0,
      active: v.active,
    };
  };

  const error = create.error ?? update.error ?? saveVariants.error;
  const busy = create.isPending || update.isPending || saveVariants.isPending;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const errors: Record<number, string> = {};
    const resolved = (v: VariantDraft) => parseAmount(v.price.trim() ? v.price : basePrice, currency);
    variants.forEach((v, i) => {
      if (resolved(v) === null) errors[i] = t("errors.validation.title");
    });
    setPriceErrors(errors);
    setBaseError(variants.some((v) => !v.price.trim()) && resolved({ ...emptyVariant() }) === null ? t("errors.validation.title") : undefined);
    if (Object.keys(errors).length) return;
    const details = {
      name: name.trim(),
      category_id: categoryId || null,
      provider_id: providerId || null,
      brand: brand.trim() || null,
      description: description.trim() || null,
      unit,
      tax_rate: taxRate === "" ? null : String(taxRate),
    };
    try {
      if (!product) {
        await create.mutateAsync({ ...details, images: [], variants: variants.map(toInput), published: false });
        toast(t("products.created"));
        await navigate({ to: "/products" });
        return;
      }
      await update.mutateAsync(details);
      const changed = variants.filter((v, i) => !v.id || JSON.stringify(toInput(v)) !== JSON.stringify(toInput(draftsOf(product, currency)[i] ?? emptyVariant())));
      if (changed.length) {
        await saveVariants.mutateAsync(changed.map((v) => ({ id: v.id, body: toInput(v) })));
      }
      toast(t("products.updated"));
      await navigate({ to: "/products" });
    } catch (err) {
      if (isApiError(err)) window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  return (
    <form onSubmit={submit}>
      <PageHeader
        title={product ? product.name : t("products.new")}
        actions={
          <>
            <Button type="button" variant="secondary" onClick={() => history.back()}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" loading={busy}>
              {t("common.save")}
            </Button>
          </>
        }
      />
      <ErrorBanner error={error} />
      <Card>
        <div className="grid gap-4 md:grid-cols-2">
          <Field label={t("common.name")} className="md:col-span-2">
            {(p) => <Input {...p} required maxLength={160} autoFocus={!product} value={name} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <Field label={`${t("products.price")} (${currency})`} hint={t("products.basePriceHint")} error={baseError}>
            {(p) => (
              <Input {...p} inputMode="decimal" required={variants.some((v) => !v.price.trim())} value={basePrice} onChange={(e) => setBasePrice(e.target.value)} />
            )}
          </Field>
          <Field label={t("products.description")} optional className="md:col-span-2">
            {(p) => <Textarea {...p} rows={3} maxLength={5000} value={description} onChange={(e) => setDescription(e.target.value)} />}
          </Field>
        </div>
        <details className="mt-4" open={Boolean(product && (brand || categoryId || providerId || taxRate !== ""))}>
          <summary className="cursor-pointer text-sm text-muted">{t("products.moreDetails")}</summary>
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <Field label={t("products.brand")} optional>
              {(p) => <Input {...p} maxLength={80} value={brand} onChange={(e) => setBrand(e.target.value)} />}
            </Field>
            <Field label={t("products.unit")}>
              {(p) => (
                <Select {...p} value={unit} onChange={(e) => setUnit(e.target.value as Unit)}>
                  {UNITS.map((u) => (
                    <option key={u} value={u}>
                      {t(`products.units.${u}`)}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label={t("products.category")} optional>
              {(p) => (
                <Select {...p} value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
                  <option value="">{t("common.none")}</option>
                  {categories.data?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label={t("products.provider")} optional>
              {(p) => (
                <Select {...p} value={providerId} onChange={(e) => setProviderId(e.target.value)}>
                  <option value="">{t("common.none")}</option>
                  {providers.data?.items
                    .filter((pr) => pr.active || pr.id === providerId)
                    .map((pr) => (
                      <option key={pr.id} value={pr.id}>
                        {pr.name}
                      </option>
                    ))}
                </Select>
              )}
            </Field>
            <Field label={t("products.taxRate")} hint={t("products.taxRateHint")} optional>
              {(p) => (
                <Input {...p} type="number" min={0} max={100} step="0.01" value={taxRate} onChange={(e) => setTaxRate(e.target.value)} />
              )}
            </Field>
          </div>
        </details>
      </Card>

      <details
        className="mt-6"
        open={variants.length > 1 || variants.some((v) => v.attributes.trim() || !v.active)}
      >
        <summary className="cursor-pointer rounded-md border border-line bg-surface px-4 py-3 text-sm font-medium">
          {t("products.variantsToggle")}
          <span className="ml-2 font-normal text-muted">{t("products.variantsHint")}</span>
        </summary>
      <VariantGenerator
        key={categoryType ?? "free"}
        initialType={categoryType ?? guessType(variants.map((v) => parseAttributes(v.attributes)))}
        existing={variants.length}
        onGenerate={generate}
      />

      <Card className="mt-6">
        <CardTitle
          action={
            <Button type="button" size="sm" variant="secondary" onClick={() => setVariants((all) => [...all, emptyVariant()])}>
              <Plus className="size-4" aria-hidden />
              {t("products.addVariant")}
            </Button>
          }
        >
          {t("products.variants")}
        </CardTitle>
        <div className="flex flex-col gap-6">
          {variants.map((v, i) => (
            <fieldset key={v.id ?? `new-${i}`} className="grid gap-4 rounded-md border border-line p-4 md:grid-cols-3">
              <legend className="px-1 text-sm font-medium text-muted">
                {v.attributes.trim() || `${t("products.variant")} ${i + 1}`}
              </legend>
              <Field label={`${t("products.price")} (${currency})`} hint={t("products.variantPriceHint")} error={priceErrors[i]} optional>
                {(p) => (
                  <Input {...p} inputMode="decimal" placeholder={basePrice} value={v.price} onChange={(e) => setVariant(i, { price: e.target.value })} />
                )}
              </Field>
              <Field label={t("products.attributes")} hint={t("products.attributesHint")} optional>
                {(p) => <Input {...p} value={v.attributes} onChange={(e) => setVariant(i, { attributes: e.target.value })} />}
              </Field>
              <details className="grid gap-4 md:col-span-3 md:grid-cols-3" open={Boolean(v.id && (v.sku || v.barcode || v.qr_code))}>
                <summary className="cursor-pointer text-sm text-muted md:col-span-3">{t("products.moreOptions")}</summary>
              <Field label={t("products.minStock")}>
                {(p) => (
                  <Input {...p} type="number" min={0} value={v.min_stock} onChange={(e) => setVariant(i, { min_stock: e.target.value })} />
                )}
              </Field>
              <Field label={t("products.sku")} hint={v.id ? undefined : t("products.skuHint")} optional={!v.id}>
                {(p) => <Input {...p} maxLength={64} value={v.sku} onChange={(e) => setVariant(i, { sku: e.target.value.toUpperCase() })} />}
              </Field>
              <Field label={t("products.barcode")} optional>
                {(p) => <Input {...p} maxLength={128} inputMode="numeric" value={v.barcode} onChange={(e) => setVariant(i, { barcode: e.target.value })} />}
              </Field>
              <Field label={t("products.qrCode")} hint={t("products.qrCodeHint")} optional>
                {(p) => <Input {...p} maxLength={512} value={v.qr_code} onChange={(e) => setVariant(i, { qr_code: e.target.value })} />}
              </Field>
              </details>
              <div className="flex items-center justify-between md:col-span-3">
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={v.active} onChange={(e) => setVariant(i, { active: e.target.checked })} />
                  {t("common.active")}
                </label>
                <div className="flex gap-1">
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    setVariants((all) => [
                      ...all.slice(0, i + 1),
                      { ...v, id: undefined, sku: "", barcode: "", qr_code: "", attributes: "" },
                      ...all.slice(i + 1),
                    ])
                  }
                >
                  <Copy className="size-4" aria-hidden />
                  {t("products.duplicateVariant")}
                </Button>
                {!v.id && variants.length > 1 && (
                  <Button type="button" size="sm" variant="ghost" onClick={() => setVariants((all) => all.filter((_, j) => j !== i))}>
                    <Trash2 className="size-4" aria-hidden />
                    {t("products.removeVariant")}
                  </Button>
                )}
                </div>
              </div>
            </fieldset>
          ))}
        </div>
      </Card>
      </details>
    </form>
  );
}

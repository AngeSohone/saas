import { SaleFields, emptySale, saleBody, saleDraftOf } from "@/components/sale-editor";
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
import { Check, ChevronDown, Copy, Loader2, Plus, RotateCcw, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { ProductMediaEditor } from "@/components/product-media-editor";
import { VariantGenerator } from "@/components/variant-generator";
import { Button, Card, CardTitle, ErrorBanner, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui";
import {
  useCategories,
  useCreateProduct,
  useProduct,
  useProviders,
  useAddVariant,
  useSaveVariants,
  useUpdateProduct,
} from "@/lib/queries";
import { attributesKey, guessType } from "@/lib/product-types";
import { cn, formatAttributes, parseAttributes } from "@/lib/utils";
import { useShop } from "@/shop";

const UNITS: Unit[] = ["piece", "kg", "l", "m", "pack"];

interface VariantDraft {
  id?: string;
  sku: string;
  barcode: string;
  qr_code: string;
  attributes: string;
  title: string; // shown to the customer when ordering
  price: string;
  otherPrices: { amount: number; currency: Currency }[];
  min_stock: string;
  active: boolean;
  open?: boolean; // the row shows its details (screen only, never sent)
}

const emptyVariant = (): VariantDraft => ({
  sku: "", barcode: "", qr_code: "", attributes: "", title: "", price: "", otherPrices: [], min_stock: "0", active: true,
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
      title: v.title ?? "",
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
  return <ProductForm key={existing.data?.id ?? "new"} product={existing.data} />;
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
  const addVariant = useAddVariant(product);
  const [validating, setValidating] = useState<number | null>(null); // the card whose Valider is saving

  const [name, setName] = useState(product?.name ?? "");
  const [categoryId, setCategoryId] = useState(product?.category_id ?? "");
  const [providerId, setProviderId] = useState(product?.provider_id ?? "");
  const [brand, setBrand] = useState(product?.brand ?? "");
  const [description, setDescription] = useState(product?.description ?? "");
  const [unit, setUnit] = useState<Unit>(product?.unit ?? "piece");
  const [taxRate, setTaxRate] = useState(product?.tax_rate ?? "");
  const [sale, setSale] = useState(() => saleDraftOf(product?.discount));
  // the product's price: every variant sells at it unless it has a price of its own
  const [basePrice, setBasePrice] = useState(() => (product ? draftsOf(product, currency)[0]?.price ?? "" : ""));
  const [variants, setVariants] = useState<VariantDraft[]>(() =>
    product
      ? draftsOf(product, currency).map((v) => (v.price === basePrice ? { ...v, price: "" } : v))
      : [emptyVariant()],
  );
  const [photos, setPhotos] = useState<string[]>(product?.images ?? []);
  const [video, setVideo] = useState<string | null>(product?.video ?? null);
  const [baseError, setBaseError] = useState<string>();
  const [saving, setSaving] = useState(false); // from the click until the list is shown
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
      title: v.title.trim() || null,
      prices: [{ amount: own ?? 0, currency }, ...v.otherPrices],
      min_stock: Number(v.min_stock) || 0,
      active: v.active,
    };
  };

  const error = create.error ?? update.error ?? saveVariants.error ?? addVariant.error;
  const busy = create.isPending || update.isPending || saveVariants.isPending;

  /** "Valider" on a new variant card: check it, then save it at once when the product already exists (a product
   * being created is saved as a whole with Enregistrer: the card is only checked and folded). */
  async function validateVariant(i: number) {
    const v = variants[i]!;
    const own = parseAmount(v.price.trim() ? v.price : basePrice, currency);
    if (own === null) return setPriceErrors((all) => ({ ...all, [i]: t("errors.validation.title") }));
    setPriceErrors((all) => ({ ...all, [i]: "" }));
    if (!product) return setVariant(i, { open: false });
    setValidating(i);
    try {
      const known = new Set(variants.flatMap((x) => (x.id ? [x.id] : [])));
      const result = await addVariant.mutateAsync(toInput(v));
      const created = result.variants.find((x) => !known.has(x.id));
      setVariant(i, { id: created?.id, open: false });
      toast(t("products.variantSaved"));
    } catch {
      // the error banner at the top shows why
      window.scrollTo({ top: 0, behavior: "smooth" });
    } finally {
      setValidating(null);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const errors: Record<number, string> = {};
    const resolved = (v: VariantDraft) => parseAmount(v.price.trim() ? v.price : basePrice, currency);
    variants.forEach((v, i) => {
      if (v.active && resolved(v) === null) errors[i] = t("errors.validation.title");
    });
    setPriceErrors(errors);
    setBaseError(variants.some((v) => v.active && !v.price.trim()) && resolved({ ...emptyVariant() }) === null ? t("errors.validation.title") : undefined);
    if (Object.keys(errors).length) return;
    setSaving(true);
    const details = {
      name: name.trim(),
      category_id: categoryId || null,
      provider_id: providerId || null,
      brand: brand.trim() || null,
      description: description.trim() || null,
      unit,
      tax_rate: taxRate === "" ? null : String(taxRate),
      discount: saleBody(sale, t),
    };
    try {
      if (!product) {
        await create.mutateAsync({ ...details, images: photos, video, variants: variants.map(toInput), published: false });
        toast(t("products.created"));
        await navigate({ to: "/products" });
        return;
      }
      const updated = await update.mutateAsync({ ...details, images: photos, video });
      const saved = new Map(draftsOf(product, currency).map((d) => [d.id, d]));
      const changed = variants.filter(
        (v) => !v.id || JSON.stringify(toInput(v)) !== JSON.stringify(toInput(saved.get(v.id) ?? emptyVariant())),
      );
      if (changed.length) {
        await saveVariants.mutateAsync({
          variants: changed.map((v) => ({ id: v.id, body: toInput(v) })),
          version: updated.version, // the details save above moved the product to its next version
        });
      }
      toast(t("products.updated"));
      await navigate({ to: "/products" });
    } catch (err) {
      setSaving(false);
      if (isApiError(err)) window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  return (
    <form onSubmit={submit}>
      {saving && (
        <div
          role="status"
          aria-live="polite"
          className="fixed inset-0 z-50 flex flex-col items-center justify-center gap-3 bg-surface/70 backdrop-blur-sm"
        >
          <Loader2 className="size-12 animate-spin text-brand" aria-hidden />
          <span className="text-sm font-medium">{t("products.saving")}</span>
        </div>
      )}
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
              <Input {...p} inputMode="decimal" required={variants.some((v) => v.active && !v.price.trim())} value={basePrice} onChange={(e) => setBasePrice(e.target.value)} />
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

      <Card className="mt-6">
        <CardTitle>{t("sale.cardTitle")}</CardTitle>
        <p className="-mt-2 mb-4 text-sm text-muted">{t("sale.cardHint")}</p>
        <SaleFields draft={sale} onChange={setSale} />
        {sale.percent && (
          <Button type="button" variant="ghost" className="mt-3" onClick={() => setSale(emptySale())}>
            {t("sale.remove")}
          </Button>
        )}
      </Card>

      <ProductMediaEditor photos={photos} onPhotos={setPhotos} video={video} onVideo={setVideo} />

      <details
        className="mt-6"
        open={variants.filter((v) => v.active).length > 1 || variants.some((v) => v.active && (v.attributes.trim() || v.title.trim()))}
      >
        <summary className="cursor-pointer rounded-md border border-line bg-surface px-4 py-3 text-sm font-medium">
          {t("products.variantsToggle")}
          <span className="ml-2 font-normal text-muted">{t("products.variantsHint")}</span>
        </summary>

        <Card className="mt-3">
          <CardTitle
            action={
              <Button type="button" size="sm" onClick={() => setVariants((all) => [...all, { ...emptyVariant(), open: true }])}>
                <Plus className="size-4" aria-hidden />
                {t("products.addVariant")}
              </Button>
            }
          >
            {t("products.variants")}{" "}
            <span className="text-sm font-normal text-muted tabular-nums">{variants.filter((v) => v.active).length}</span>
          </CardTitle>
          <ul className="flex flex-col gap-3">
            {variants.map((v, i) =>
              !v.active ? null : (
                <li key={v.id ?? `new-${i}`} className="rounded-xl border border-line bg-surface">
                  <div className="grid items-start gap-3 p-3 md:grid-cols-[2rem_1fr_11rem_auto]">
                    <span className="hidden size-8 items-center justify-center rounded-full bg-brand-soft text-sm font-semibold text-brand-dark md:flex" aria-hidden>
                      {variants.slice(0, i + 1).filter((x) => x.active).length}
                    </span>
                    <Field label={t("products.variantTitle")} hint={t("products.variantTitleHint")} optional>
                      {(p) => (
                        <Input
                          {...p}
                          maxLength={80}
                          autoFocus={Boolean(v.open && !v.id)}
                          placeholder={t("products.variantTitlePlaceholder")}
                          value={v.title}
                          onChange={(e) => setVariant(i, { title: e.target.value })}
                        />
                      )}
                    </Field>
                    <Field label={`${t("products.price")} (${currency})`} error={priceErrors[i]} optional>
                      {(p) => (
                        <Input {...p} inputMode="decimal" placeholder={basePrice || "0"} value={v.price} onChange={(e) => setVariant(i, { price: e.target.value })} />
                      )}
                    </Field>
                    <div className="flex items-center gap-1 md:mt-7">
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        aria-expanded={Boolean(v.open)}
                        aria-label={t("products.moreOptions")}
                        title={t("products.moreOptions")}
                        onClick={() => setVariant(i, { open: !v.open })}
                      >
                        <ChevronDown className={cn("size-4 transition-transform", v.open && "rotate-180")} aria-hidden />
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        aria-label={t("products.duplicateVariant")}
                        title={t("products.duplicateVariant")}
                        onClick={() =>
                          setVariants((all) => [
                            ...all.slice(0, i + 1),
                            { ...v, id: undefined, sku: "", barcode: "", qr_code: "", attributes: "", title: "", open: true },
                            ...all.slice(i + 1),
                          ])
                        }
                      >
                        <Copy className="size-4" aria-hidden />
                      </Button>
                      {variants.filter((x) => x.active).length > 1 && (
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          aria-label={t("common.delete")}
                          title={t("common.delete")}
                          onClick={() => {
                            // a saved variant has a history (stock, orders): it is taken off sale, not erased
                            if (v.id && !confirm(t("products.deleteVariantConfirm"))) return;
                            setVariants((all) => (v.id ? all.map((x, j) => (j === i ? { ...x, active: false } : x)) : all.filter((_, j) => j !== i)));
                          }}
                        >
                          <Trash2 className="size-4" aria-hidden />
                        </Button>
                      )}
                    </div>
                  </div>
                  {!v.open && (v.attributes.trim() || !v.title.trim()) && (
                    <p className="-mt-1 px-3 pb-3 text-xs text-muted md:pl-14">
                      {t("products.customerSees")}{" "}
                      <span className="font-medium text-ink">{v.title.trim() || v.attributes.trim() || name.trim() || `${t("products.variant")} ${i + 1}`}</span>
                    </p>
                  )}
                  {v.open && (
                    <div className="grid gap-4 border-t border-line p-3 md:grid-cols-2 md:pl-14">
                      <Field label={t("products.attributes")} hint={t("products.attributesHint")} optional className="md:col-span-2">
                        {(p) => <Input {...p} value={v.attributes} onChange={(e) => setVariant(i, { attributes: e.target.value })} />}
                      </Field>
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
                    </div>
                  )}
                  {!v.id && (
                    <div className="flex items-center justify-between gap-3 border-t border-line bg-canvas/60 px-3 py-2.5 md:pl-14">
                      <span className="text-xs text-muted">{t(product ? "products.validateHint" : "products.validateHintNew")}</span>
                      <Button type="button" size="sm" loading={validating === i} onClick={() => void validateVariant(i)}>
                        <Check className="size-4" aria-hidden />
                        {t("products.validate")}
                      </Button>
                    </div>
                  )}
                </li>
              ),
            )}
          </ul>
          <Button
            type="button"
            variant="secondary"
            className="mt-4 w-full border-dashed"
            onClick={() => setVariants((all) => [...all, { ...emptyVariant(), open: true }])}
          >
            <Plus className="size-4" aria-hidden />
            {t("products.addVariant")}
          </Button>
          {variants.some((v) => v.id && !v.active) && (
            <div className="mt-6 border-t border-line pt-4">
              <p className="mb-2 text-sm font-medium text-muted">{t("products.deletedVariants")}</p>
              <ul className="flex flex-col gap-2">
                {variants.map((v, i) =>
                  v.id && !v.active ? (
                    <li key={v.id} className="flex items-center justify-between gap-3 text-sm">
                      <span className="text-muted line-through">{v.title.trim() || v.attributes.trim() || v.sku || `${t("products.variant")} ${i + 1}`}</span>
                      <Button type="button" size="sm" variant="ghost" onClick={() => setVariant(i, { active: true })}>
                        <RotateCcw className="size-4" aria-hidden />
                        {t("products.restore")}
                      </Button>
                    </li>
                  ) : null,
                )}
              </ul>
            </div>
          )}
        </Card>

        <details className="mt-3 rounded-md border border-line bg-surface px-4 py-3">
          <summary className="cursor-pointer text-sm font-medium">{t("products.generator.title")}</summary>
          <VariantGenerator
            key={categoryType ?? "free"}
            initialType={categoryType ?? guessType(variants.map((v) => parseAttributes(v.attributes)))}
            existing={variants.length}
            onGenerate={generate}
          />
        </details>
      </details>
    </form>
  );
}

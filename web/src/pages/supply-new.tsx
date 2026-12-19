import { amountToInput, type Currency, formatMoney, parseAmount } from "@gnango/api-client";
import { useNavigate } from "@tanstack/react-router";
import { Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { type PickedVariant, ProductPicker } from "@/components/product-picker";
import { useToast } from "@/components/toast";
import { Button, Card, CardTitle, EmptyState, ErrorBanner, Field, Input, PageHeader, Select, Table, Td, Textarea, Th } from "@/components/ui";
import { locale } from "@/i18n";
import { useCreateSupply, useProviders, useSetThresholds } from "@/lib/queries";
import { useShop } from "@/shop";

interface Line {
  variantId: string;
  label: string;
  quantity: string;
  unitCost: string;
  productId: string;
  threshold: string; // alert level: the stock below which the product is flagged as low
  was: number; // what the catalog has now
}

export function SupplyNewPage({ providerId: initialProvider }: { providerId?: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const toast = useToast();
  const shop = useShop();
  const currency = (shop.current?.currency ?? "XOF") as Currency;
  const providers = useProviders();
  const create = useCreateSupply();
  const setThresholds = useSetThresholds();
  const canSetThreshold = shop.can("catalog.write");
  const [providerId, setProviderId] = useState(initialProvider ?? "");
  const [reference, setReference] = useState("");
  const [notes, setNotes] = useState("");
  const [fees, setFees] = useState("");
  const [discount, setDiscount] = useState("");
  const [lines, setLines] = useState<Line[]>([]);

  const add = ({ product, variant, label }: PickedVariant) => {
    setLines((all) => [
      ...all,
      {
        variantId: variant.id,
        label,
        quantity: "1",
        unitCost: amountToInput(variant.cost_price?.amount, currency),
        productId: product.id,
        threshold: String(variant.min_stock),
        was: variant.min_stock,
      },
    ]);
    if (!providerId && product.provider_id) setProviderId(product.provider_id);
  };
  const setLine = (i: number, patch: Partial<Line>) => setLines((all) => all.map((l, j) => (j === i ? { ...l, ...patch } : l)));

  const parsed = lines.map((l) => ({ ...l, qty: Number(l.quantity), cost: parseAmount(l.unitCost, currency) }));
  const valid =
    parsed.length > 0 &&
    parsed.every(
      (l) =>
        Number.isInteger(l.qty) &&
        l.qty > 0 &&
        l.cost !== null &&
        (l.threshold.trim() === "" || (Number.isInteger(Number(l.threshold)) && Number(l.threshold) >= 0)),
    );
  const subtotal = parsed.reduce((sum, l) => sum + (l.cost ?? 0) * (l.qty || 0), 0);
  const feesMinor = parseAmount(fees || "0", currency) ?? 0;
  const discountMinor = parseAmount(discount || "0", currency) ?? 0;

  async function submit(e: FormEvent) {
    e.preventDefault();
    const supply = await create.mutateAsync({
      currency,
      provider_id: providerId || null,
      reference: reference.trim() || null,
      notes: notes.trim() || null,
      fees: feesMinor ? { amount: feesMinor, currency } : null,
      discount: discountMinor ? { amount: discountMinor, currency } : null,
      lines: parsed.map((l) => ({ variant_id: l.variantId, quantity: l.qty, unit_cost: { amount: l.cost!, currency }, label: l.label })),
    });
    const changed = lines
      .filter((l) => l.threshold.trim() !== "" && Number(l.threshold) !== l.was)
      .map((l) => ({ productId: l.productId, variantId: l.variantId, min_stock: Number(l.threshold) }));
    if (canSetThreshold && changed.length) {
      // the supply is saved: a failure here must not lose it
      await setThresholds.mutateAsync(changed).catch(() => toast(t("supplies.thresholdFailed"), "error"));
    }
    toast(t("supplies.createdOk"));
    await navigate({ to: "/supplies/$supplyId", params: { supplyId: supply.id } });
  }

  return (
    <form onSubmit={(e) => void submit(e).catch(() => window.scrollTo({ top: 0 }))}>
      <PageHeader
        title={t("supplies.new")}
        actions={
          <>
            <Button type="button" variant="secondary" onClick={() => history.back()}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" loading={create.isPending} disabled={!valid}>
              {t("common.save")}
            </Button>
          </>
        }
      />
      <ErrorBanner error={create.error} />
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <Card>
          <CardTitle>{t("supplies.lines")}</CardTitle>
          <div className="mb-4">
            <ProductPicker onPick={add} exclude={new Set(lines.map((l) => l.variantId))} />
          </div>
          {lines.length === 0 ? (
            <EmptyState>{t("supplies.searchProduct")}</EmptyState>
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th>{t("products.variant")}</Th>
                  <Th className="w-28">{t("common.quantity")}</Th>
                  <Th className="w-40">{t("supplies.unitCost")}</Th>
                  {canSetThreshold && <Th className="w-32">{t("supplies.threshold")}</Th>}
                  <Th className="text-right">{t("supplies.lineTotal")}</Th>
                  <Th />
                </tr>
              </thead>
              <tbody>
                {parsed.map((l, i) => (
                  <tr key={l.variantId}>
                    <Td>{l.label}</Td>
                    <Td>
                      <Input aria-label={t("common.quantity")} type="number" min={1} step={1} value={l.quantity} onChange={(e) => setLine(i, { quantity: e.target.value })} />
                    </Td>
                    <Td>
                      <Input aria-label={t("supplies.unitCost")} inputMode="decimal" aria-invalid={l.cost === null} value={l.unitCost} onChange={(e) => setLine(i, { unitCost: e.target.value })} />
                    </Td>
                    {canSetThreshold && (
                      <Td>
                        <Input
                          aria-label={t("supplies.threshold")}
                          type="number"
                          min={0}
                          step={1}
                          value={l.threshold}
                          onChange={(e) => setLine(i, { threshold: e.target.value })}
                        />
                      </Td>
                    )}
                    <Td className="text-right tabular-nums">
                      {l.cost !== null && l.qty > 0 ? formatMoney({ amount: l.cost * l.qty, currency }, locale()) : "—"}
                    </Td>
                    <Td>
                      <Button type="button" size="sm" variant="ghost" aria-label={t("common.delete")} onClick={() => setLines((all) => all.filter((_, j) => j !== i))}>
                        <Trash2 className="size-4" aria-hidden />
                      </Button>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
          {canSetThreshold && lines.length > 0 && <p className="mt-3 text-xs text-muted">{t("supplies.thresholdHint")}</p>}
        </Card>
        <Card>
          <div className="flex flex-col gap-4">
            <Field label={t("supplies.provider")} optional>
              {(p) => (
                <Select {...p} value={providerId} onChange={(e) => setProviderId(e.target.value)}>
                  <option value="">{t("supplies.noProvider")}</option>
                  {providers.data?.items.filter((pr) => pr.active).map((pr) => (
                    <option key={pr.id} value={pr.id}>
                      {pr.name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
            <Field label={t("supplies.reference")} optional>
              {(p) => <Input {...p} maxLength={80} value={reference} onChange={(e) => setReference(e.target.value)} />}
            </Field>
            <Field label={`${t("supplies.fees")} (${currency})`} hint={t("supplies.feesHint")} optional>
              {(p) => <Input {...p} inputMode="decimal" value={fees} onChange={(e) => setFees(e.target.value)} />}
            </Field>
            <Field label={`${t("supplies.discount")} (${currency})`} optional>
              {(p) => <Input {...p} inputMode="decimal" value={discount} onChange={(e) => setDiscount(e.target.value)} />}
            </Field>
            <Field label={t("supplies.notes")} optional>
              {(p) => <Textarea {...p} maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} />}
            </Field>
            <dl className="flex flex-col gap-1 border-t border-line pt-4 text-sm">
              <div className="flex justify-between"><dt className="text-muted">{t("supplies.subtotal")}</dt><dd className="tabular-nums">{formatMoney({ amount: subtotal, currency }, locale())}</dd></div>
              <div className="flex justify-between text-base font-semibold"><dt>{t("common.total")}</dt><dd className="tabular-nums">{formatMoney({ amount: subtotal + feesMinor - discountMinor, currency }, locale())}</dd></div>
            </dl>
          </div>
        </Card>
      </div>
    </form>
  );
}

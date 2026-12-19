import { Plus, Wand2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, Card, CardTitle, Field, Input, Select } from "@/components/ui";
import { combinations, MAX_VARIANTS, PRODUCT_TYPES } from "@/lib/product-types";
import { cn } from "@/lib/utils";

/** Pick a product type, tick its sizes / colours…, and get one variant per combination. */
export function VariantGenerator({
  initialType,
  existing,
  onGenerate,
}: {
  initialType: string;
  /** how many variants the product already has (the limit counts them) */
  existing: number;
  onGenerate: (combos: Record<string, string>[], price: string) => void;
}) {
  const { t } = useTranslation();
  const [type, setType] = useState(initialType);
  const [picked, setPicked] = useState<Record<string, string[]>>({});
  const [custom, setCustom] = useState<Record<string, string>>({});
  const [extra, setExtra] = useState<Record<string, string[]>>({});
  const [price, setPrice] = useState("");

  const spec = PRODUCT_TYPES.find((p) => p.id === type) ?? PRODUCT_TYPES[0]!;
  const axes = [...spec.axes];
  // "other": the owner names its own axes
  const [ownAxes, setOwnAxes] = useState<string[]>([]);
  const [newAxis, setNewAxis] = useState("");
  const allAxes = type === "other" ? ownAxes.map((key) => ({ key, values: [] as string[] })) : axes;

  const toggle = (axis: string, value: string) =>
    setPicked((p) => {
      const now = p[axis] ?? [];
      return { ...p, [axis]: now.includes(value) ? now.filter((v) => v !== value) : [...now, value] };
    });

  const addCustom = (axis: string) => {
    const value = (custom[axis] ?? "").trim();
    if (!value) return;
    setExtra((e) => ({ ...e, [axis]: [...(e[axis] ?? []).filter((v) => v !== value), value] }));
    setPicked((p) => ({ ...p, [axis]: [...(p[axis] ?? []).filter((v) => v !== value), value] }));
    setCustom((c) => ({ ...c, [axis]: "" }));
  };

  const keys = new Set(allAxes.map((a) => a.key));
  const selection = Object.fromEntries(Object.entries(picked).filter(([k]) => keys.has(k)));
  const combos = combinations(selection);
  const count = Object.values(selection).some((v) => v.length) ? combos.length : 0;
  const tooMany = existing + count > MAX_VARIANTS;

  return (
    <Card className="mt-6">
      <CardTitle>{t("products.generator.title")}</CardTitle>
      <p className="mb-4 text-sm text-muted">{t("products.generator.intro")}</p>
      <div className="grid gap-4 md:grid-cols-2">
        <Field label={t("products.generator.type")}>
          {(p) => (
            <Select {...p} value={type} onChange={(e) => setType(e.target.value)}>
              {PRODUCT_TYPES.map((pt) => (
                <option key={pt.id} value={pt.id}>
                  {t(`products.generator.types.${pt.id}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("products.generator.price")} hint={t("products.generator.priceHint")} optional>
          {(p) => <Input {...p} inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value)} />}
        </Field>
      </div>

      {type === "other" && (
        <div className="mt-4 flex flex-wrap items-end gap-2">
          <Field label={t("products.generator.newAxis")} className="min-w-48 flex-1">
            {(p) => (
              <Input
                {...p}
                value={newAxis}
                placeholder={t("products.generator.newAxisExample")}
                onChange={(e) => setNewAxis(e.target.value)}
              />
            )}
          </Field>
          <Button
            type="button"
            variant="secondary"
            onClick={() => {
              const key = newAxis.trim().toLowerCase();
              if (key && !ownAxes.includes(key)) setOwnAxes((a) => [...a, key]);
              setNewAxis("");
            }}
          >
            <Plus className="size-4" aria-hidden />
            {t("products.generator.addAxis")}
          </Button>
        </div>
      )}

      <div className="mt-5 flex flex-col gap-5">
        {allAxes.map((axis) => {
          const values = [...axis.values, ...(extra[axis.key] ?? []).filter((v) => !axis.values.includes(v))];
          return (
            <div key={axis.key}>
              <div className="mb-2 text-sm font-medium capitalize">{axis.key}</div>
              <div className="flex flex-wrap gap-2" role="group" aria-label={axis.key}>
                {values.map((value) => {
                  const on = (picked[axis.key] ?? []).includes(value);
                  return (
                    <button
                      key={value}
                      type="button"
                      aria-pressed={on}
                      onClick={() => toggle(axis.key, value)}
                      className={cn(
                        "rounded-full border px-3 py-1 text-sm transition-colors",
                        on ? "border-brand bg-brand-soft font-medium text-brand-text" : "border-line hover:border-brand/50",
                      )}
                    >
                      {value}
                    </button>
                  );
                })}
              </div>
              <div className="mt-2 flex max-w-xs gap-2">
                <Input
                  aria-label={`${t("products.generator.otherValue")} (${axis.key})`}
                  value={custom[axis.key] ?? ""}
                  placeholder={t("products.generator.otherValue")}
                  onChange={(e) => setCustom((c) => ({ ...c, [axis.key]: e.target.value }))}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      addCustom(axis.key);
                    }
                  }}
                />
                <Button type="button" variant="secondary" size="sm" onClick={() => addCustom(axis.key)}>
                  <Plus className="size-4" aria-hidden />
                  <span className="sr-only">{t("common.add")}</span>
                </Button>
              </div>
            </div>
          );
        })}
        {allAxes.length === 0 && <p className="text-sm text-muted">{t("products.generator.noAxis")}</p>}
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <Button
          type="button"
          disabled={count === 0 || tooMany}
          onClick={() => {
            onGenerate(combos, price);
            setPicked({});
          }}
        >
          <Wand2 className="size-4" aria-hidden />
          {t("products.generator.generate", { count })}
        </Button>
        {tooMany && <span className="text-sm text-danger">{t("products.generator.tooMany", { max: MAX_VARIANTS })}</span>}
        {count > 0 && !tooMany && <span className="text-sm text-muted">{t("products.generator.hint")}</span>}
      </div>
    </Card>
  );
}

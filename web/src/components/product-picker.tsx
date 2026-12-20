import type { Product, Variant } from "@gnango/api-client";
import { Search } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Input } from "@/components/ui";
import { useProducts } from "@/lib/queries";
import { useDebounced } from "@/lib/use-debounced";
import { variantLabel } from "@/lib/utils";

export interface PickedVariant {
  product: Product;
  variant: Variant;
  label: string;
}

/** Search by name, reference, barcode or QR code (a barcode scanner types the code and Enter). */
export function ProductPicker({ onPick, exclude }: { onPick: (picked: PickedVariant) => void; exclude: Set<string> }) {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const query = useDebounced(q.trim(), 200);
  const products = useProducts({ q: query || undefined, limit: 10 });
  const options =
    query.length > 0
      ? (products.data?.items ?? []).flatMap((product) =>
          product.variants
            .filter((v) => v.active && !exclude.has(v.id))
            .map((variant) => ({ product, variant, label: variantLabel(product.name, variant.attributes, variant.title) })),
        )
      : [];

  const pick = (option: PickedVariant) => {
    onPick(option);
    setQ("");
  };

  return (
    <div className="relative">
      <Search className="pointer-events-none absolute left-3 top-3.5 size-4 text-muted" aria-hidden />
      <Input
        type="search"
        className="pl-9"
        aria-label={t("supplies.searchProduct")}
        placeholder={t("supplies.searchProduct")}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            const exact = options.find((o) => [o.variant.sku, o.variant.barcode, o.variant.qr_code].includes(query));
            const only = options.length === 1 ? options[0] : undefined;
            const target = exact ?? only;
            if (target) pick(target);
          }
        }}
      />
      {options.length > 0 && (
        <ul role="listbox" className="absolute z-20 mt-1 max-h-72 w-full overflow-y-auto rounded-md border border-line bg-surface shadow-lg">
          {options.map((o) => (
            <li key={o.variant.id}>
              <button
                type="button"
                role="option"
                aria-selected={false}
                className="flex w-full justify-between gap-3 px-3 py-2 text-left hover:bg-brand-soft"
                onClick={() => pick(o)}
              >
                <span>{o.label}</span>
                <code className="text-xs text-muted">{o.variant.sku}</code>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

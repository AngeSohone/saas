import { BadgePercent } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  emptySale,
  SaleFields,
  saleBody,
} from "@/components/sale-editor";
import { useToast } from "@/components/toast";
import { Button, Dialog, ErrorBanner, Field, Select } from "@/components/ui";
import { useCategories, useSetDiscounts } from "@/lib/queries";

/** Products page: start (or end) a sale on the whole shop or a category: Soldes d'hiver, Black Friday… */
export function BulkSale() {
  const { t } = useTranslation();
  const toast = useToast();
  const categories = useCategories();
  const apply = useSetDiscounts();
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState("all");
  const [draft, setDraft] = useState(emptySale());
  const body = saleBody(draft, t);
  const target =
    scope === "all"
      ? { all_products: true }
      : { all_products: false, category_id: scope };

  const run = (discount: ReturnType<typeof saleBody>) =>
    apply.mutate(
      { ...target, discount },
      {
        onSuccess: ({ updated }) => {
          toast(t("sale.bulkDone", { count: updated }));
          setOpen(false);
        },
      },
    );

  return (
    <>
      <Button variant="secondary" onClick={() => setOpen(true)}>
        <BadgePercent className="size-4" aria-hidden />
        {t("sale.bulkOpen")}
      </Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title={t("sale.bulkTitle")}
        footer={
          <>
            <Button
              variant="ghost"
              loading={apply.isPending}
              onClick={() => run(null)}
            >
              {t("sale.bulkEnd")}
            </Button>
            <Button
              loading={apply.isPending}
              disabled={!body}
              onClick={() => run(body)}
            >
              {t("sale.bulkApply")}
            </Button>
          </>
        }
      >
        <div className="flex flex-col gap-4">
          <ErrorBanner error={apply.error} />
          <Field label={t("sale.bulkScope")}>
            {(p) => (
              <Select {...p} value={scope} onChange={(e) => setScope(e.target.value)}>
                <option value="all">{t("sale.bulkAll")}</option>
                {categories.data?.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <SaleFields draft={draft} onChange={setDraft} />
        </div>
      </Dialog>
    </>
  );
}

import type { Category } from "@gnango/api-client";
import { Pencil, Plus } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Button, Card, Dialog, EmptyState, ErrorBanner, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { PRODUCT_TYPES } from "@/lib/product-types";
import { useCategories, useCreateCategory, useRenameCategory } from "@/lib/queries";

/** Categories as a tree (parent → children), with create and rename. */
export function CategoriesPage() {
  const { t } = useTranslation();
  const categories = useCategories();
  const [editing, setEditing] = useState<Category | "new" | null>(null);
  const all = categories.data ?? [];
  const children = (parent: string | null) =>
    all.filter((c) => (c.parent_id ?? null) === parent).sort((a, b) => a.name.localeCompare(b.name));

  const render = (parent: string | null, depth: number): React.ReactNode =>
    children(parent).map((c) => (
      <li key={c.id}>
        <div className="flex items-center justify-between border-b border-line py-2" style={{ paddingLeft: `${depth * 1.5}rem` }}>
          <span>{c.name}</span>
          <Button size="sm" variant="ghost" aria-label={`${t("categories.rename")} ${c.name}`} onClick={() => setEditing(c)}>
            <Pencil className="size-4" aria-hidden />
          </Button>
        </div>
        <ul>{render(c.id, depth + 1)}</ul>
      </li>
    ));

  return (
    <>
      <PageHeader
        title={t("categories.title")}
        actions={
          <Button onClick={() => setEditing("new")}>
            <Plus className="size-4" aria-hidden />
            {t("categories.new")}
          </Button>
        }
      />
      <ErrorBanner error={categories.error} onRetry={() => void categories.refetch()} />
      {categories.isLoading ? (
        <Spinner />
      ) : all.length === 0 ? (
        <EmptyState>{t("categories.empty")}</EmptyState>
      ) : (
        <Card>
          <ul>{render(null, 0)}</ul>
        </Card>
      )}
      {editing && <CategoryDialog category={editing === "new" ? undefined : editing} all={all} onClose={() => setEditing(null)} />}
    </>
  );
}

function CategoryDialog({ category, all, onClose }: { category?: Category; all: Category[]; onClose: () => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const create = useCreateCategory();
  const rename = useRenameCategory();
  const [name, setName] = useState(category?.name ?? "");
  const [parent, setParent] = useState("");
  const [productType, setProductType] = useState(category?.product_type ?? "");
  const mutation = category ? rename : create;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (category) await rename.mutateAsync({ category, name: name.trim(), product_type: productType || null });
    else await create.mutateAsync({ name: name.trim(), parent_id: parent || null, product_type: productType || null });
    toast(t("categories.saved"));
    onClose();
  }

  return (
    <Dialog open onClose={onClose} title={category ? t("categories.rename") : t("categories.new")}>
      <form className="flex flex-col gap-4" onSubmit={(e) => void submit(e).catch(() => undefined)}>
        <ErrorBanner error={mutation.error} />
        <Field label={t("common.name")}>
          {(p) => <Input {...p} required autoFocus maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />}
        </Field>
        <Field label={t("categories.productType")} hint={t("categories.productTypeHint")} optional>
          {(p) => (
            <Select {...p} value={productType} onChange={(e) => setProductType(e.target.value)}>
              <option value="">{t("common.none")}</option>
              {PRODUCT_TYPES.map((pt) => (
                <option key={pt.id} value={pt.id}>
                  {t(`products.generator.types.${pt.id}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {!category && (
          <Field label={t("categories.parent")} optional>
            {(p) => (
              <Select {...p} value={parent} onChange={(e) => setParent(e.target.value)}>
                <option value="">{t("common.none")}</option>
                {all.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        )}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" loading={mutation.isPending} disabled={!name.trim()}>
            {t("common.save")}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

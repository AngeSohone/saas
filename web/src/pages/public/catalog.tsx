import { formatMoney, parseAmount } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { ImageOff } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  Badge,
  Button,
  Card,
  Input,
  PageLoader,
  Select,
} from "@/components/ui";
import { locale } from "@/i18n";
import { useCatalog } from "@/lib/sales-queries";

import { PublicNotFound } from "./layout";

/**
 * The shop's catalogue, the page to post on social networks: every product on sale with its price, each one
 * leading to its own order page (`/p/{shop}/{product}`), where the customer picks the quantity and pays.
 */
export function CatalogPage({
  shopId,
  channel,
}: {
  shopId: string;
  channel?: string;
}) {
  const { t } = useTranslation();
  const page = useCatalog(shopId);
  const [category, setCategory] = useState("");
  const [sort, setSort] = useState<"name" | "asc" | "desc">("name");
  const [min, setMin] = useState("");
  const [max, setMax] = useState("");
  const data = page.data;
  const currency = (data?.shop.currency ?? "XOF") as "XOF" | "EUR" | "USD";
  const categories = data?.categories ?? [];
  const tops = categories.filter((c) => !c.parent_id);
  const topOf = (id: string | null | undefined) => {
    const c = categories.find((x) => x.id === id);
    return c?.parent_id ?? c?.id ?? "";
  };
  // the selected category, or the top one that holds it, opens its sub-categories
  const openTop = topOf(category) || "";
  const children = categories.filter((c) => c.parent_id === openTop);
  const shown = useMemo(() => {
    if (!data) return [];
    const lo = min.trim() ? parseAmount(min, currency) : null;
    const hi = max.trim() ? parseAmount(max, currency) : null;
    const inCategory = (id: string | null | undefined) =>
      !category ||
      id === category ||
      categories.find((c) => c.id === id)?.parent_id === category;
    const out = data.items.filter((i) => {
      if (!inCategory(i.category_id)) return false;
      const price = i.price_from?.amount;
      if ((lo !== null || hi !== null) && price === undefined) return false;
      if (lo !== null && price !== undefined && price < lo) return false;
      if (hi !== null && price !== undefined && price > hi) return false;
      return true;
    });
    if (sort === "name") return out;
    const dir = sort === "asc" ? 1 : -1;
    return [...out].sort(
      (a, b) =>
        dir * ((a.price_from?.amount ?? 0) - (b.price_from?.amount ?? 0)),
    );
  }, [data, category, categories, min, max, sort, currency]);
  if (page.isLoading) return <PageLoader />;
  if (!data) return <PublicNotFound />;
  const { shop } = data;
  const items = shown;
  const filtered = Boolean(category || min.trim() || max.trim());

  return (
    <div className="flex flex-col gap-5">
      <header>
        <h1 className="font-display text-2xl font-semibold">{shop.name}</h1>
        <p className="text-sm text-muted">{t("catalogPage.subtitle")}</p>
      </header>
      {data.items.length > 1 && (
        <div className="flex flex-col gap-3">
          {tops.length > 0 && (
            <div
              className="flex flex-wrap gap-2"
              role="group"
              aria-label={t("catalogPage.categories")}
            >
              <Button
                size="sm"
                variant={category ? "secondary" : "primary"}
                aria-pressed={!category}
                onClick={() => setCategory("")}
              >
                {t("catalogPage.all")}
              </Button>
              {tops.map((c) => (
                <Button
                  key={c.id}
                  size="sm"
                  variant={openTop === c.id ? "primary" : "secondary"}
                  aria-pressed={openTop === c.id}
                  onClick={() => setCategory(c.id)}
                >
                  {c.name}
                </Button>
              ))}
            </div>
          )}
          {children.length > 0 && (
            <div className="flex flex-wrap gap-2" role="group">
              <Button
                size="sm"
                variant={category === openTop ? "primary" : "ghost"}
                aria-pressed={category === openTop}
                onClick={() => setCategory(openTop)}
              >
                {t("catalogPage.all")}
              </Button>
              {children.map((c) => (
                <Button
                  key={c.id}
                  size="sm"
                  variant={category === c.id ? "primary" : "ghost"}
                  aria-pressed={category === c.id}
                  onClick={() => setCategory(c.id)}
                >
                  {c.name}
                </Button>
              ))}
            </div>
          )}
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Input
              inputMode="decimal"
              aria-label={t("catalogPage.priceMin")}
              placeholder={t("catalogPage.priceMin")}
              value={min}
              onChange={(e) => setMin(e.target.value)}
            />
            <Input
              inputMode="decimal"
              aria-label={t("catalogPage.priceMax")}
              placeholder={t("catalogPage.priceMax")}
              value={max}
              onChange={(e) => setMax(e.target.value)}
            />
            <Select
              className="col-span-2"
              aria-label={t("catalogPage.sort")}
              value={sort}
              onChange={(e) => setSort(e.target.value as typeof sort)}
            >
              <option value="name">{t("catalogPage.sortName")}</option>
              <option value="asc">{t("catalogPage.sortAsc")}</option>
              <option value="desc">{t("catalogPage.sortDesc")}</option>
            </Select>
          </div>
        </div>
      )}
      {items.length === 0 ? (
        <p className="rounded-md bg-surface px-4 py-6 text-center text-sm text-muted">
          {filtered ? t("catalogPage.noMatch") : t("catalogPage.empty")}
          {filtered && (
            <Button
              className="ml-2"
              size="sm"
              variant="ghost"
              onClick={() => {
                setCategory("");
                setMin("");
                setMax("");
              }}
            >
              {t("catalogPage.reset")}
            </Button>
          )}
        </p>
      ) : (
        <ul className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
          {items.map((item) => (
            <li key={item.product_id}>
              <Link
                to="/p/$shopId/$productId"
                params={{ shopId, productId: item.product_id }}
                search={channel ? { ch: channel } : {}}
                className="block h-full focus-visible:outline-2 focus-visible:outline-offset-2"
              >
                <Card className="flex h-full flex-col gap-2 p-0">
                  {item.image ? (
                    <img
                      src={item.image}
                      alt=""
                      loading="lazy"
                      className="aspect-square w-full rounded-t-lg object-cover"
                    />
                  ) : (
                    <div className="grid aspect-square w-full place-items-center rounded-t-lg bg-surface text-muted">
                      <ImageOff className="size-8" aria-hidden />
                    </div>
                  )}
                  <div className="flex flex-1 flex-col gap-1 px-3 pb-3">
                    <p className="font-medium">{item.name}</p>
                    {item.price_from && (
                      <p className="text-sm">
                        {item.several_prices && (
                          <span className="text-muted">
                            {t("catalogPage.from")}{" "}
                          </span>
                        )}
                        {formatMoney(item.price_from, locale())}
                      </p>
                    )}
                    <span className="mt-auto pt-1">
                      {item.available ? (
                        <span className="text-sm font-medium text-accent">
                          {t("catalogPage.order")}
                        </span>
                      ) : (
                        <Badge>{t("catalogPage.soldOut")}</Badge>
                      )}
                    </span>
                  </div>
                </Card>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

import { ShopReviews } from "@/components/product-reviews";
import { SaleBadge, SalePrice } from "@/components/sale";
import { Stars } from "@/components/stars";
import { formatMoney } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { Check, ImageOff, ShoppingCart } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge, Button, Card, PageLoader, Select } from "@/components/ui";
import { locale } from "@/i18n";
import { addToCart, useCart } from "@/lib/cart";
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
  const [pick, setPick] = useState<[number, number] | null>(null);
  const data = page.data;
  const cart = useCart(shopId);
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [justAdded, setJustAdded] = useState("");
  const [full, setFull] = useState(false);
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
    const lo = pick?.[0] ?? null;
    const hi = pick?.[1] ?? null;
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
  }, [data, category, categories, pick, sort]);
  // the slider spans this shop's own prices, from its cheapest to its dearest article
  const bounds = useMemo(() => {
    const prices = (data?.items ?? []).flatMap((i) =>
      i.price_from ? [i.price_from.amount] : [],
    );
    if (prices.length < 2) return null;
    const lo = Math.min(...prices);
    const hi = Math.max(...prices);
    if (lo === hi) return null;
    const raw = (hi - lo) / 50;
    const step = Math.max(1, 10 ** Math.floor(Math.log10(raw)));
    return { lo, hi, step };
  }, [data]);
  const low = Math.max(pick?.[0] ?? bounds?.lo ?? 0, bounds?.lo ?? 0);
  const high = Math.min(pick?.[1] ?? bounds?.hi ?? 0, bounds?.hi ?? 0);
  if (page.isLoading) return <PageLoader />;
  if (!data) return <PublicNotFound />;
  const { shop } = data;
  const items = shown;
  // a shop with many categories lists them in an aside on the left instead of a row of chips
  const aside = categories.length > 6;
  const filtered = Boolean(category || pick);

  return (
    <div className="flex flex-col gap-5">
      <header className="flex items-center gap-3">
        {shop.logo && (
          <img
            src={shop.logo}
            alt=""
            className="size-14 rounded-xl border border-line bg-white object-contain"
          />
        )}
        <div>
          <h1 className="font-display text-2xl font-semibold">{shop.name}</h1>
          <p className="text-sm text-muted">{t("catalogPage.subtitle")}</p>
          {data.rating != null && data.review_count > 0 && (
            <p className="mt-1 flex items-center gap-1 text-xs text-muted">
              <Stars value={data.rating} />
              <span>
                {data.rating.toFixed(1)} ({t("reviews.count", { count: data.review_count })})
              </span>
            </p>
          )}
        </div>
        {cart.count > 0 && (
          <Link
            to="/c/$shopId/cart"
            params={{ shopId }}
            className="ml-auto inline-flex shrink-0 items-center gap-2 rounded-full bg-accent px-4 py-2.5 text-sm font-semibold text-white shadow-lg"
          >
            <ShoppingCart className="size-4" aria-hidden />
            {t("catalogPage.viewCart", { count: cart.count })}
          </Link>
        )}
      </header>
      <div
        className={
          aside ? "grid items-start gap-5 md:grid-cols-[13rem_1fr]" : "contents"
        }
      >
        {aside && (
          <nav
            aria-label={t("catalogPage.categories")}
            className="flex items-start gap-1 overflow-x-auto rounded-2xl bg-surface p-2 shadow-md md:sticky md:flex-col md:items-stretch md:gap-0.5 md:top-3 md:max-h-[calc(100dvh-2rem)] md:overflow-y-auto"
          >
            {[{ id: "", name: t("catalogPage.all") }, ...tops].map((c) => {
              const active = c.id ? openTop === c.id : !category;
              return (
                <div
                  key={c.id || "all"}
                  className="flex shrink-0 items-start gap-1 md:block md:shrink"
                >
                  <button
                    type="button"
                    aria-pressed={active}
                    onClick={() => setCategory(c.id)}
                    className={`whitespace-nowrap rounded-full px-4 py-2 text-left text-sm transition-colors md:w-full ${active ? "bg-brand-soft font-medium text-ink" : "text-ink/80 hover:bg-canvas"}`}
                  >
                    {c.name}
                  </button>
                  {active && c.id && children.length > 0 && (
                    <div className="flex gap-1 md:ml-4 md:mt-0.5 md:flex-col md:gap-0.5 md:border-l md:border-line md:pl-2">
                      {children.map((k) => (
                        <button
                          key={k.id}
                          type="button"
                          aria-pressed={category === k.id}
                          onClick={() => setCategory(k.id)}
                          className={`whitespace-nowrap rounded-full px-3 py-1.5 text-left text-sm ${category === k.id ? "bg-brand-soft font-medium" : "text-ink/70 hover:bg-canvas"}`}
                        >
                          {k.name}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </nav>
        )}
        <div className="flex min-w-0 flex-col gap-5">
          {data.items.length > 1 && (
            <div className="flex flex-col gap-3">
              {!aside && tops.length > 0 && (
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
              {!aside && children.length > 0 && (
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
                {bounds && (
                  <div className="col-span-2 flex flex-col gap-1 sm:col-span-4">
                    <p className="flex justify-between text-sm">
                      <span className="text-muted">
                        {t("catalogPage.price")}
                      </span>
                      <span className="font-medium tabular-nums">
                        {formatMoney({ amount: low, currency }, locale())} –{" "}
                        {formatMoney({ amount: high, currency }, locale())}
                      </span>
                    </p>
                    <div className="grid grid-cols-2 gap-3">
                      <input
                        type="range"
                        className="range-green w-full"
                        aria-label={t("catalogPage.priceMin")}
                        min={bounds.lo}
                        max={bounds.hi}
                        step={bounds.step}
                        value={low}
                        onChange={(e) => {
                          const v = Math.min(Number(e.target.value), high);
                          setPick([v, high]);
                        }}
                      />
                      <input
                        type="range"
                        className="range-green w-full"
                        aria-label={t("catalogPage.priceMax")}
                        min={bounds.lo}
                        max={bounds.hi}
                        step={bounds.step}
                        value={high}
                        onChange={(e) => {
                          const n = Number(e.target.value);
                          // the last notch is the dearest article, whatever the step
                          const v = Math.max(
                            n >= bounds.hi - bounds.step ? bounds.hi : n,
                            low,
                          );
                          setPick([low, v]);
                        }}
                      />
                    </div>
                  </div>
                )}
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
                    setPick(null);
                  }}
                >
                  {t("catalogPage.reset")}
                </Button>
              )}
            </p>
          ) : (
            <ul
              className={`grid grid-cols-2 gap-3 md:grid-cols-3 ${aside ? "" : "lg:grid-cols-4"}`}
            >
              {items.map((item) => (
                <li key={item.product_id}>
                  <Card className="flex h-full flex-col gap-0 overflow-hidden p-0">
                    <Link
                      to="/p/$shopId/$productId"
                      params={{ shopId, productId: item.product_id }}
                      search={channel ? { ch: channel } : {}}
                      className="flex flex-1 flex-col focus-visible:outline-2 focus-visible:outline-offset-2"
                    >
                      {item.image ? (
                        <img
                          src={item.image}
                          alt=""
                          loading="lazy"
                          className="aspect-square w-full object-cover"
                        />
                      ) : (
                        <div className="grid aspect-square w-full place-items-center bg-surface text-muted">
                          <ImageOff className="size-8" aria-hidden />
                        </div>
                      )}
                      <div className="flex flex-1 flex-col gap-1 px-3 pt-3 pb-2">
                        <p className="font-medium">{item.name}</p>
                        {(() => {
                          // with several variants to choose from, the price is the picked variant's
                          const choices = (item.variants ?? []).filter(
                            (v) => v.available,
                          );
                          const chosen =
                            choices.length > 1
                              ? (choices.find(
                                  (v) => v.variant_id === picked[item.product_id],
                                ) ?? choices[0])
                              : undefined;
                          const price = chosen?.price ?? item.price_from;
                          if (!price) return null;
                          return (
                            <p className="text-sm font-semibold tabular-nums">
                              {!chosen && item.several_prices && (
                                <span className="font-normal text-muted">
                                  {t("catalogPage.from")}{" "}
                                </span>
                              )}
                              <SalePrice
                                price={price}
                                compareAt={chosen?.compare_at}
                              />
                            </p>
                          );
                        })()}
                        <SaleBadge sale={item.sale} />
                        {item.rating != null && item.review_count > 0 && (
                          <p className="flex items-center gap-1 text-xs text-muted">
                            <Stars value={item.rating} />
                            <span>({item.review_count})</span>
                          </p>
                        )}
                        {!item.available && (
                          <Badge>{t("catalogPage.soldOut")}</Badge>
                        )}
                      </div>
                    </Link>
                    {item.available && (
                      <div className="flex flex-col gap-2 px-3 pb-3">
                        {(item.variants ?? []).length === 1 && item.variants?.[0]?.label && (
                          <p className="text-sm text-muted">{item.variants[0].label}</p>
                        )}
                        {(item.variants ?? []).filter((v) => v.available)
                          .length > 1 && (
                          <Select
                            aria-label={t("catalogPage.variant")}
                            value={
                              picked[item.product_id] ??
                              (item.variants ?? []).find((v) => v.available)
                                ?.variant_id
                            }
                            onChange={(e) =>
                              setPicked({
                                ...picked,
                                [item.product_id]: e.target.value,
                              })
                            }
                          >
                            {(item.variants ?? [])
                              .filter((v) => v.available)
                              .map((v) => (
                                <option key={v.variant_id} value={v.variant_id}>
                                  {v.label}
                                </option>
                              ))}
                          </Select>
                        )}
                        <Button
                          size="sm"
                          variant="primary"
                          className="w-full justify-center whitespace-nowrap px-2 text-[13px]"
                          onClick={() => {
                            const variantId =
                              picked[item.product_id] ??
                              (item.variants ?? []).find((v) => v.available)
                                ?.variant_id;
                            if (!variantId) return;
                            const next = addToCart(
                              cart.lines,
                              variantId,
                              data.max_units,
                            );
                            setFull(next === null);
                            if (!next) return;
                            cart.set(next);
                            setJustAdded(item.product_id);
                            setTimeout(() => setJustAdded(""), 1500);
                          }}
                        >
                          {justAdded === item.product_id ? (
                            <Check className="size-4" aria-hidden />
                          ) : (
                            <ShoppingCart className="size-4" aria-hidden />
                          )}
                          {justAdded === item.product_id
                            ? t("catalogPage.added")
                            : t("catalogPage.add")}
                        </Button>
                      </div>
                    )}
                  </Card>
                </li>
              ))}
            </ul>
          )}
          {full && (
            <p role="alert" className="text-sm text-danger">
              {t("catalogPage.full", { max: data.max_units })}
            </p>
          )}
        </div>
      </div>
      <ShopReviews shopId={shopId} />
    </div>
  );
}

import { formatMoney } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { ImageOff } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Badge, Card, PageLoader } from "@/components/ui";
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
  if (page.isLoading) return <PageLoader />;
  if (!page.data) return <PublicNotFound />;
  const { shop, items } = page.data;

  return (
    <div className="flex flex-col gap-5">
      <header>
        <h1 className="font-display text-2xl font-semibold">{shop.name}</h1>
        <p className="text-sm text-muted">{t("catalogPage.subtitle")}</p>
      </header>
      {items.length === 0 ? (
        <p className="rounded-md bg-surface px-4 py-6 text-center text-sm text-muted">
          {t("catalogPage.empty")}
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

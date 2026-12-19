import type { ProductReviews as ProductReviewsData } from "@gnango/api-client";
import { useTranslation } from "react-i18next";

import { Stars } from "@/components/stars";
import { Card, CardTitle } from "@/components/ui";
import { useProductReviews, useShopPublicReviews } from "@/lib/sales-queries";
import { locale } from "@/i18n";
import { formatDateTime } from "@/lib/utils";

/** What customers who bought the product say about it (public page). Nothing is shown without a review. */
export function ProductReviews({ shopId, productId }: { shopId: string; productId: string }) {
  const { t } = useTranslation();
  const reviews = useProductReviews(shopId, productId);
  if (!reviews.data || reviews.data.count === 0) return null;
  return <ReviewsCard title={t("reviews.title")} data={reviews.data} />;
}

function ReviewsCard({ title, data }: { title: string; data: ProductReviewsData }) {
  const { t } = useTranslation();
  return (
    <Card>
      <CardTitle
        action={
          <span className="flex items-center gap-2 text-sm">
            <Stars value={data.average ?? 0} />
            <span className="font-medium">{(data.average ?? 0).toFixed(1)}</span>
            <span className="text-muted">({t("reviews.count", { count: data.count })})</span>
          </span>
        }
      >
        {title}
      </CardTitle>
      <ul className="flex flex-col gap-4">
        {data.reviews.map((r) => (
          <li key={r.id}>
            <div className="flex items-center gap-2 text-sm">
              <Stars value={r.rating} />
              <span className="font-medium">{r.author}</span>
              <span className="text-muted">{formatDateTime(r.created_at, locale())}</span>
            </div>
            {r.comment && <p className="mt-1 whitespace-pre-line text-sm text-ink/80">{r.comment}</p>}
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** What customers who ordered say about the shop itself (public catalogue). */
export function ShopReviews({ shopId }: { shopId: string }) {
  const { t } = useTranslation();
  const reviews = useShopPublicReviews(shopId);
  if (!reviews.data || reviews.data.count === 0) return null;
  return <ReviewsCard title={t("reviews.shopTitle")} data={reviews.data} />;
}

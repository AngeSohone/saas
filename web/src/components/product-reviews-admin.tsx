import { Eye, EyeOff } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Stars } from "@/components/stars";
import { Badge, Button, Card, CardTitle } from "@/components/ui";
import { useHideReview, useShopReviews } from "@/lib/sales-queries";
import { locale } from "@/i18n";
import { formatDateTime } from "@/lib/utils";
import { useShop } from "@/shop";

/** Back-office: the customers' reviews of the product; the owner can hide one from the public page. */
export function ProductReviewsAdmin({ productId }: { productId?: string }) {
  const { t } = useTranslation();
  const shop = useShop();
  const reviews = useShopReviews(productId);
  const hide = useHideReview();
  if (!reviews.data?.length) return null;
  return (
    <Card>
      <CardTitle>{productId ? t("reviews.title") : t("reviews.latest")}</CardTitle>
      <ul className="flex flex-col gap-4">
        {reviews.data.map((r) => (
          <li key={r.id} className="flex items-start justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <Stars value={r.rating} />
                <span className="font-medium">{r.author}</span>
                {!productId && <span className="text-muted">· {r.product_name || t("reviews.shopReview")}</span>}
                <span className="text-muted">{formatDateTime(r.created_at, locale())}</span>
                {r.hidden && <Badge tone="warning">{t("reviews.hidden")}</Badge>}
              </div>
              {r.comment && <p className="mt-1 whitespace-pre-line text-sm text-ink/80">{r.comment}</p>}
            </div>
            {shop.can("sales.orders.manage") && (
              <Button
                size="sm"
                variant="ghost"
                loading={hide.isPending && hide.variables?.id === r.id}
                onClick={() => hide.mutate({ id: r.id, hidden: !r.hidden })}
              >
                {r.hidden ? <Eye className="size-4" aria-hidden /> : <EyeOff className="size-4" aria-hidden />}
                {r.hidden ? t("reviews.show") : t("reviews.hide")}
              </Button>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

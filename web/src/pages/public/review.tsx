import type { ReviewForm } from "@gnango/api-client";
import { Check } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { StarInput } from "@/components/stars";
import { Button, Card, ErrorBanner, PageLoader, Textarea } from "@/components/ui";
import { useReviewForm, useSubmitReview, useSubmitShopReview } from "@/lib/sales-queries";

import { PublicLayout, PublicNotFound } from "./layout";

/** `/review/{token}`: the customer who paid rates the products of their order (the email's link). */
export function ReviewPage({ token }: { token: string }) {
  const { t } = useTranslation();
  const form = useReviewForm(token);
  if (form.isLoading) return <PageLoader />;
  if (!form.data) return <PublicNotFound />;
  const { shop, items } = form.data;
  return (
    <PublicLayout>
      <header className="mb-6 flex items-center gap-3">
        {shop.logo && (
          <img src={shop.logo} alt="" className="size-12 rounded-lg border border-line bg-white object-contain" />
        )}
        <div>
          <h1 className="font-display text-xl font-bold">{t("reviews.pageTitle")}</h1>
          <p className="text-sm text-muted">{t("reviews.pageIntro", { shop: shop.name, number: form.data.order_number })}</p>
        </div>
      </header>
      <div className="flex flex-col gap-4">
        <ShopReviewCard token={token} shop={shop.name} review={form.data.shop_review ?? null} />
        {items.map((item) => (
          <ReviewCard key={item.product_id} token={token} item={item} />
        ))}
      </div>
    </PublicLayout>
  );
}

function ShopReviewCard({
  token,
  shop,
  review,
}: {
  token: string;
  shop: string;
  review: ReviewForm["shop_review"] | null;
}) {
  const { t } = useTranslation();
  const submit = useSubmitShopReview(token);
  return (
    <RatingCard
      title={t("reviews.aboutShop", { shop })}
      initial={review ?? null}
      pending={submit.isPending}
      error={submit.error}
      onSend={(rating, comment, done) => submit.mutate({ rating, comment }, { onSuccess: done })}
    />
  );
}

function ReviewCard({ token, item }: { token: string; item: ReviewForm["items"][number] }) {
  const submit = useSubmitReview(token);
  return (
    <RatingCard
      title={item.name}
      image={item.image}
      initial={item.review ?? null}
      pending={submit.isPending}
      error={submit.error}
      onSend={(rating, comment, done) =>
        submit.mutate({ productId: item.product_id, rating, comment }, { onSuccess: done })
      }
    />
  );
}

function RatingCard({
  title,
  image,
  initial,
  pending,
  error,
  onSend,
}: {
  title: string;
  image?: string | null;
  initial: { rating: number; comment?: string | null } | null;
  pending: boolean;
  error: unknown;
  onSend: (rating: number, comment: string, done: () => void) => void;
}) {
  const { t } = useTranslation();
  const [rating, setRating] = useState(initial?.rating ?? 0);
  const [comment, setComment] = useState(initial?.comment ?? "");
  const [saved, setSaved] = useState(false);
  return (
    <Card>
      <div className="mb-3 flex items-center gap-3">
        {image && <img src={image} alt="" className="size-14 rounded-lg object-cover" />}
        <h2 className="font-medium">{title}</h2>
      </div>
      <StarInput
        value={rating}
        onChange={(n) => {
          setRating(n);
          setSaved(false);
        }}
      />
      <Textarea
        className="mt-3"
        rows={3}
        maxLength={1000}
        aria-label={t("reviews.comment")}
        placeholder={t("reviews.commentPlaceholder")}
        value={comment}
        onChange={(e) => {
          setComment(e.target.value);
          setSaved(false);
        }}
      />
      <ErrorBanner error={error} />
      <div className="mt-3 flex items-center gap-3">
        <Button disabled={rating === 0} loading={pending} onClick={() => onSend(rating, comment, () => setSaved(true))}>
          {initial ? t("reviews.update") : t("reviews.send")}
        </Button>
        {(saved || (initial && !pending)) && (
          <span className="flex items-center gap-1 text-sm text-brand-dark">
            <Check className="size-4" aria-hidden /> {t("reviews.thanks")}
          </span>
        )}
      </div>
    </Card>
  );
}

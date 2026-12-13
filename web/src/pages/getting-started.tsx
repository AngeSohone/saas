import { Link } from "@tanstack/react-router";
import {
  BadgeCheck,
  Check,
  ChevronDown,
  Circle,
  Lock,
  PlayCircle,
  Rocket,
  X,
} from "lucide-react";
import { type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Badge, Button, Card, PageHeader } from "@/components/ui";
import { STEPS, type TourStep, useTourProgress } from "@/lib/getting-started";
import { walkthrough } from "@/lib/walkthrough";
import { useMembers, useProducts, useShopChannels } from "@/lib/queries";
import { cn } from "@/lib/utils";
import { useShop } from "@/shop";

/** What the shop's own data already proves, so those steps tick themselves. */
function useAutoDone(): Set<string> {
  const shop = useShop();
  const products = useProducts({ limit: 1 });
  const channels = useShopChannels(shop.can("marketing.channels.manage"));
  const members = useMembers(shop.can("account.members.manage"));
  const done = new Set<string>();
  if (products.data?.items.length) done.add("product");
  if (channels.data?.some((c) => c.linked)) done.add("social");
  if ((members.data?.length ?? 0) > 1) done.add("team");
  return done;
}

function useTour() {
  const shop = useShop();
  const progress = useTourProgress(
    shop.current?.shop_id ?? "",
    shop.me?.userId ?? "",
  );
  const auto = useAutoDone();
  // publishing is the owner's alone: a seller does not even see those steps
  const steps = STEPS.filter(
    (s) => !s.permission.startsWith("marketing.") || shop.can(s.permission),
  ).map((s) => ({
    step: s,
    allowed: shop.can(s.permission),
    done: auto.has(s.id) || progress.done.has(s.id),
    byHand: !auto.has(s.id),
  }));
  const todo = steps.filter((s) => s.allowed);
  return {
    ...progress,
    steps,
    doneCount: todo.filter((s) => s.done).length,
    total: todo.length,
  };
}

/** `/getting-started`: what each person in the shop can do, how to do it, and where to start. */
export function GettingStartedPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const tour = useTour();
  const owner = shop.can("catalog.write");
  return (
    <>
      <PageHeader
        title={t("tour.title")}
        subtitle={t(owner ? "tour.subtitleOwner" : "tour.subtitleSeller", {
          shop: shop.current?.name ?? "",
        })}
        actions={
          <Button onClick={walkthrough.start}>
            <PlayCircle className="size-4" aria-hidden />
            {t("walkthrough.start")}
          </Button>
        }
      />
      <Progress done={tour.doneCount} total={tour.total} />
      {!owner && (
        <p className="mb-4 flex items-start gap-2 rounded-lg bg-brand-soft p-3 text-sm text-brand-dark">
          <BadgeCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
          {t("tour.sellerNote")}
        </p>
      )}
      <ol className="flex flex-col gap-3">
        {tour.steps.map((s, i) => (
          <StepCard
            key={s.step.id}
            n={i + 1}
            step={s.step}
            allowed={s.allowed}
            done={s.done}
            onToggle={
              s.byHand && s.allowed ? () => tour.toggle(s.step.id) : undefined
            }
          />
        ))}
      </ol>
    </>
  );
}

function Progress({ done, total }: { done: number; total: number }) {
  const { t } = useTranslation();
  return (
    <div className="mb-5">
      <div className="mb-1 flex items-center justify-between text-sm">
        <span className="font-medium">
          {t("tour.progress", { done, total })}
        </span>
        {done === total && total > 0 && (
          <Badge tone="brand">{t("tour.complete")}</Badge>
        )}
      </div>
      <div
        className="h-2 overflow-hidden rounded-full bg-canvas"
        role="progressbar"
        aria-valuenow={done}
        aria-valuemin={0}
        aria-valuemax={total}
      >
        <div
          className="h-full bg-brand transition-all"
          style={{ width: `${total ? (done / total) * 100 : 0}%` }}
        />
      </div>
    </div>
  );
}

function StepCard({
  n,
  step,
  allowed,
  done,
  onToggle,
}: {
  n: number;
  step: TourStep;
  allowed: boolean;
  done: boolean;
  onToggle?: () => void;
}) {
  const { t } = useTranslation();
  const base = `tour.steps.${step.id}`;
  return (
    <li>
      <Card className={cn(!allowed && "bg-canvas text-muted")}>
        <div className="flex items-start gap-3">
          <span
            className={cn(
              "mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold",
              done ? "bg-brand text-ink" : "bg-canvas text-muted",
            )}
            aria-label={done ? t("tour.done") : undefined}
          >
            {done ? <Check className="size-4" aria-hidden /> : n}
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="font-semibold text-ink">{t(`${base}.title`)}</h2>
            <p className="text-sm">{t(`${base}.body`)}</p>
            <details className="group mt-2 text-sm">
              <summary className="inline-flex cursor-pointer items-center gap-1 text-brand-dark">
                {t("tour.how")}
                <ChevronDown
                  className="size-4 transition group-open:rotate-180"
                  aria-hidden
                />
              </summary>
              <ol className="mt-2 list-decimal space-y-1 pl-5">
                {Array.from({ length: step.how }, (_, k) => (
                  <li key={k}>{t(`${base}.how${k + 1}`)}</li>
                ))}
              </ol>
            </details>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              {allowed ? (
                <Link to={step.to}>
                  <Button size="sm" variant={done ? "secondary" : "primary"}>
                    {t(`${base}.action`)}
                  </Button>
                </Link>
              ) : (
                <Badge>
                  <Lock className="mr-1 size-3" aria-hidden />
                  {t("tour.ownerOnly")}
                </Badge>
              )}
              {onToggle && (
                <button
                  type="button"
                  onClick={onToggle}
                  className="inline-flex items-center gap-1 text-sm text-muted hover:text-ink"
                >
                  {done ? (
                    <Check className="size-4" aria-hidden />
                  ) : (
                    <Circle className="size-4" aria-hidden />
                  )}
                  {t(done ? "tour.unmark" : "tour.mark")}
                </button>
              )}
            </div>
          </div>
        </div>
      </Card>
    </li>
  );
}

/** Dashboard: where the shop stands, until the person closes it (they can come back from the menu). */
export function GettingStartedCard(): ReactNode {
  const { t } = useTranslation();
  const tour = useTour();
  if (tour.dismissed || (tour.total > 0 && tour.doneCount === tour.total))
    return null;
  const next = tour.steps.find((s) => s.allowed && !s.done);
  return (
    <Card className="mb-6 border-brand/40 bg-brand-soft">
      <div className="flex items-start gap-3">
        <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-white text-brand-text">
          <Rocket className="size-5" aria-hidden />
        </div>
        <div className="min-w-0 flex-1">
          <h2 className="font-semibold">{t("tour.cardTitle")}</h2>
          <p className="text-sm text-muted">
            {t("tour.progress", { done: tour.doneCount, total: tour.total })}
            {next &&
              ` · ${t("tour.next", { step: t(`tour.steps.${next.step.id}.title`) })}`}
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Link to="/getting-started">
              <Button size="sm">{t("tour.open")}</Button>
            </Link>
            <Button size="sm" variant="secondary" onClick={walkthrough.start}>
              <PlayCircle className="size-4" aria-hidden />
              {t("walkthrough.start")}
            </Button>
          </div>
        </div>
        <button
          type="button"
          aria-label={t("tour.dismiss")}
          title={t("tour.dismiss")}
          onClick={() => tour.dismiss(true)}
          className="rounded-md p-1 text-muted hover:bg-white"
        >
          <X className="size-4" aria-hidden />
        </button>
      </div>
    </Card>
  );
}

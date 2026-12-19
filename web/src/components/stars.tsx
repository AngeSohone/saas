import { Star } from "lucide-react";
import { useTranslation } from "react-i18next";

import { cn } from "@/lib/utils";

/** A rating from 1 to 5 as stars (read only). */
export function Stars({ value, className }: { value: number; className?: string }) {
  const { t } = useTranslation();
  return (
    <span
      role="img"
      aria-label={t("reviews.outOf", { value: value.toFixed(1) })}
      className={cn("inline-flex items-center gap-0.5", className)}
    >
      {[1, 2, 3, 4, 5].map((n) => (
        <Star
          key={n}
          className={cn("size-4", n <= Math.round(value) ? "fill-amber-400 text-amber-400" : "text-line")}
          aria-hidden
        />
      ))}
    </span>
  );
}

/** Pick a rating by tapping a star. */
export function StarInput({ value, onChange }: { value: number; onChange: (n: number) => void }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center gap-1" role="radiogroup" aria-label={t("reviews.yourRating")}>
      {[1, 2, 3, 4, 5].map((n) => (
        <button
          key={n}
          type="button"
          role="radio"
          aria-checked={value === n}
          aria-label={t("reviews.outOf", { value: n })}
          onClick={() => onChange(n)}
          className="rounded p-1 hover:scale-110"
        >
          <Star className={cn("size-8", n <= value ? "fill-amber-400 text-amber-400" : "text-line")} aria-hidden />
        </button>
      ))}
    </div>
  );
}

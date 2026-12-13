import { formatMoney, type Money } from "@gnango/api-client";
import { type KeyboardEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { locale } from "@/i18n";
import { cn } from "@/lib/utils";

/**
 * Categorical slots, softer hues that sit with the light-green theme (picked by eye, not run through the
 * palette validator; several sit below 3:1 on white, so the legend table always carries names and figures). Fixed order, never cycled:
 * an 8th category and beyond fold into "Autres" (neutral gray).
 */
export const SLOTS = [
  "#2f9e75", // green
  "#f2a541", // amber
  "#4f7cac", // steel blue
  "#e0715b", // coral
  "#8e6fc7", // violet
  "#4fb3c9", // sky
  "#c2a02e", // mustard
] as const;
export const OTHER_COLOR = "#b4bcb7";
export const UNCATEGORIZED = "none";
export const OTHERS = "others";

export interface CategoryRow {
  category_id: string | null;
  on_hand: number;
  lines: number;
  value?: Money | null;
}

export interface Slice {
  key: string; // category id, UNCATEGORIZED or OTHERS
  name: string;
  color: string;
  units: number;
  lines: number;
  value: Money | null;
  share: number;
}

const keyOf = (r: CategoryRow) => r.category_id ?? UNCATEGORIZED;

/**
 * Colours follow the category, not its rank: slots go to the 7 biggest categories of the unfiltered
 * stock (`baseline`), so filtering by location or low stock never repaints a surviving slice.
 */
export function buildSlices(
  baseline: CategoryRow[],
  current: CategoryRow[],
  name: (key: string) => string,
): Slice[] {
  const slotted = [...baseline]
    .filter((r) => r.on_hand > 0)
    .sort((a, b) => b.on_hand - a.on_hand || keyOf(a).localeCompare(keyOf(b)))
    .slice(0, SLOTS.length)
    .map(keyOf);
  const total = current.reduce((sum, r) => sum + Math.max(r.on_hand, 0), 0);
  if (!total) return [];
  const slices: Slice[] = [];
  let others: Slice | null = null;
  for (const r of current) {
    if (r.on_hand <= 0) continue;
    const slot = slotted.indexOf(keyOf(r));
    if (slot >= 0) {
      slices.push({
        key: keyOf(r),
        name: name(keyOf(r)),
        color: SLOTS[slot]!,
        units: r.on_hand,
        lines: r.lines,
        value: r.value ?? null,
        share: r.on_hand / total,
      });
    } else {
      others ??= {
        key: OTHERS,
        name: name(OTHERS),
        color: OTHER_COLOR,
        units: 0,
        lines: 0,
        value: null,
        share: 0,
      };
      others.units += r.on_hand;
      others.lines += r.lines;
      others.share = others.units / total;
      if (r.value)
        others.value = {
          amount: (others.value?.amount ?? 0) + r.value.amount,
          currency: r.value.currency,
        };
    }
  }
  // slot order keeps every slice in the same place, and adjacent colours are the validated pairs
  slices.sort(
    (a, b) =>
      SLOTS.indexOf(a.color as (typeof SLOTS)[number]) -
      SLOTS.indexOf(b.color as (typeof SLOTS)[number]),
  );
  return others ? [...slices, others] : slices;
}

/** Whole percents that add up to 100 (largest remainder), so the legend never shows 101 %. */
export function wholePercents(shares: number[]): number[] {
  const raw = shares.map((s) => s * 100);
  const out = raw.map(Math.floor);
  let left = Math.round(100 - out.reduce((a, b) => a + b, 0));
  const order = raw
    .map((r, i) => [r - Math.floor(r), i] as const)
    .sort((a, b) => b[0] - a[0]);
  for (const [, i] of order) {
    if (left <= 0) break;
    out[i]! += 1;
    left -= 1;
  }
  return out;
}

const SIZE = 220;
const R = SIZE / 2 - 4;
const C = SIZE / 2;

function arc(start: number, end: number, radius = R): string {
  const point = (a: number) => [
    C + radius * Math.sin(a),
    C - radius * Math.cos(a),
  ];
  const [x0, y0] = point(start);
  const [x1, y1] = point(end);
  return `M ${C} ${C} L ${x0} ${y0} A ${radius} ${radius} 0 ${end - start > Math.PI ? 1 : 0} 1 ${x1} ${y1} Z`;
}

/** Stock by category: a pie (click a slice or a legend row to filter), with its figures in a table. */
export function CategoryPie({
  slices,
  selected,
  onSelect,
}: {
  slices: Slice[];
  selected: string | null;
  onSelect: (key: string) => void;
}) {
  const { t, i18n } = useTranslation();
  const [hover, setHover] = useState<{
    slice: Slice;
    x: number;
    y: number;
  } | null>(null);
  const whole = wholePercents(slices.map((s) => s.share));
  const pct = (slice: Slice) => {
    const value = whole[slices.indexOf(slice)] ?? 0;
    return value === 0
      ? "< 1 %"
      : (value / 100).toLocaleString(i18n.language, { style: "percent" });
  };
  const units = (n: number) => n.toLocaleString(i18n.language);
  const clickable = (s: Slice) => s.key !== OTHERS;
  const press = (s: Slice) => clickable(s) && onSelect(s.key);
  const onKey = (e: KeyboardEvent, s: Slice) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      press(s);
    }
  };

  let angle = 0;
  const arcs = slices.map((s) => {
    const start = angle;
    angle += s.share * 2 * Math.PI;
    return { s, start, end: angle, mid: (start + angle) / 2 };
  });

  return (
    <div className="flex flex-col gap-6 md:flex-row md:items-center">
      <div
        className="relative mx-auto shrink-0"
        style={{ width: SIZE, height: SIZE }}
      >
        <svg
          viewBox={`0 0 ${SIZE} ${SIZE}`}
          width={SIZE}
          height={SIZE}
          role="img"
          aria-label={t("stock.byCategory.chartLabel")}
          onMouseLeave={() => setHover(null)}
        >
          {arcs.map(({ s, start, end }) => {
            const dim = selected !== null && selected !== s.key;
            const props = {
              fill: s.color,
              stroke: "#ffffff",
              strokeWidth: 2, // surface gap between slices
              strokeLinejoin: "round" as const,
              opacity: dim ? 0.3 : 1,
              className: cn(
                "transition-opacity",
                clickable(s)
                  ? "cursor-pointer focus:outline-none"
                  : "cursor-default",
              ),
              onMouseMove: (e: React.MouseEvent) => {
                const box = (e.currentTarget as Element)
                  .closest("svg")!
                  .getBoundingClientRect();
                setHover({
                  slice: s,
                  x: e.clientX - box.left,
                  y: e.clientY - box.top,
                });
              },
              onClick: () => press(s),
            };
            return slices.length === 1 ? (
              <circle key={s.key} cx={C} cy={C} r={R} {...props} />
            ) : (
              <path key={s.key} d={arc(start, end)} {...props} />
            );
          })}
          {arcs.map(({ s, mid }) =>
            s.share >= 0.08 ? ( // label inside only where it fits
              <text
                key={`l-${s.key}`}
                x={C + R * 0.62 * Math.sin(slices.length === 1 ? 0 : mid)}
                y={C - R * 0.62 * Math.cos(slices.length === 1 ? 0 : mid)}
                textAnchor="middle"
                dominantBaseline="central"
                className="pointer-events-none fill-white text-[12px] font-semibold"
                style={{
                  paintOrder: "stroke",
                  stroke: "rgba(0,0,0,.35)",
                  strokeWidth: 2,
                }}
              >
                {pct(s)}
              </text>
            ) : null,
          )}
        </svg>
        {hover && (
          <div
            role="tooltip"
            className="pointer-events-none absolute z-10 w-max max-w-56 rounded-md border border-line bg-surface px-3 py-2 text-sm shadow-lg"
            style={{ left: hover.x + 12, top: hover.y + 12 }}
          >
            <div className="flex items-center gap-2 font-medium">
              <span
                className="size-2.5 rounded-sm"
                style={{ background: hover.slice.color }}
                aria-hidden
              />
              {hover.slice.name}
            </div>
            <div className="tabular-nums text-muted">
              {t("stock.byCategory.units", {
                count: hover.slice.units,
                formatted: units(hover.slice.units),
              })}{" "}
              · {pct(hover.slice)}
            </div>
            {hover.slice.value && (
              <div className="tabular-nums text-muted">
                {formatMoney(hover.slice.value, locale())}
              </div>
            )}
            {clickable(hover.slice) ? (
              <div className="mt-1 text-xs text-muted">
                {t("stock.byCategory.clickHint")}
              </div>
            ) : (
              <div className="mt-1 text-xs text-muted">
                {t("stock.byCategory.othersHint")}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="min-w-0 flex-1">
        <table className="w-full text-sm">
          <caption className="sr-only">{t("stock.byCategory.title")}</caption>
          <thead>
            <tr className="text-left text-xs text-muted">
              <th className="pb-2 font-medium">
                {t("stock.byCategory.category")}
              </th>
              <th className="pb-2 text-right font-medium">
                {t("stock.onHand")}
              </th>
              <th className="pb-2 text-right font-medium">
                {t("stock.byCategory.share")}
              </th>
            </tr>
          </thead>
          <tbody>
            {slices.map((s) => {
              const active = selected === s.key;
              return (
                <tr
                  key={s.key}
                  tabIndex={clickable(s) ? 0 : undefined}
                  role={clickable(s) ? "button" : undefined}
                  aria-pressed={clickable(s) ? active : undefined}
                  onClick={() => press(s)}
                  onKeyDown={(e) => onKey(e, s)}
                  className={cn(
                    "border-t border-line",
                    clickable(s) &&
                      "cursor-pointer hover:bg-canvas focus-visible:bg-brand-soft focus-visible:outline-none",
                    active && "bg-brand-soft font-medium",
                    selected !== null && !active && "text-muted",
                  )}
                >
                  <td className="py-2">
                    <span className="flex items-center gap-2">
                      <span
                        className="size-3 shrink-0 rounded-sm"
                        style={{ background: s.color }}
                        aria-hidden
                      />
                      <span className="truncate">{s.name}</span>
                    </span>
                  </td>
                  <td className="py-2 text-right tabular-nums">
                    {units(s.units)}
                  </td>
                  <td className="py-2 text-right tabular-nums">{pct(s)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

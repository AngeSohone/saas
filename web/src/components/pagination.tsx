import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { cn } from "@/lib/utils";

/** Rows per page in every list. */
export const PAGE_SIZE = 10;

/**
 * Server pages (`Page.next_cursor`): remembers the cursors already visited so "previous" works, and starts
 * over at page 1 whenever `resetKey` (the filters) changes.
 */
export function useCursorPager(resetKey: unknown) {
  const key = JSON.stringify(resetKey ?? null);
  const [state, setState] = useState<{ key: string; cursors: (string | undefined)[] }>({ key, cursors: [undefined] });
  const cursors = state.key === key ? state.cursors : [undefined];
  return {
    cursor: cursors[cursors.length - 1],
    page: cursors.length,
    next: (nextCursor: string) => setState({ key, cursors: [...cursors, nextCursor] }),
    prev: () => setState({ key, cursors: cursors.slice(0, -1) }),
  };
}

/** Pages over a list already in memory (small lists the API returns whole). */
export function usePaged<T>(items: readonly T[] | undefined, resetKey?: unknown) {
  const key = JSON.stringify(resetKey ?? null);
  const [state, setState] = useState({ key, page: 1 });
  const all = items ?? [];
  const pages = Math.max(1, Math.ceil(all.length / PAGE_SIZE));
  const page = Math.min(state.key === key ? state.page : 1, pages);
  return {
    items: all.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE),
    pagination: {
      page,
      pages,
      total: all.length,
      count: Math.min(PAGE_SIZE, all.length - (page - 1) * PAGE_SIZE),
      onPage: (p: number) => setState({ key, page: p }),
    } satisfies PaginationProps,
  };
}

interface PaginationProps {
  page: number;
  /** Rows shown on this page. */
  count: number;
  /** Known for in-memory lists; server lists only know whether there is a next page. */
  pages?: number;
  total?: number;
  hasNext?: boolean;
  onPage?: (page: number) => void;
  onNext?: () => void;
  onPrev?: () => void;
  busy?: boolean;
}

/** "Lignes 11–20 sur 45", previous / page numbers / next. Hidden when everything fits on one page. */
export function Pagination({ page, count, pages, total, hasNext, onPage, onNext, onPrev, busy }: PaginationProps) {
  const { t } = useTranslation();
  const canNext = pages !== undefined ? page < pages : !!hasNext;
  if (page === 1 && !canNext) return null;
  const from = count === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const to = (page - 1) * PAGE_SIZE + count;
  const go = (p: number) => (onPage ? onPage(p) : p > page ? onNext?.() : onPrev?.());

  return (
    <nav
      aria-label={t("pagination.label")}
      className={cn("mt-3 flex flex-wrap items-center justify-between gap-3 text-sm", busy && "opacity-60")}
    >
      <p className="text-muted">
        {total !== undefined
          ? t("pagination.rangeOf", { from, to, total })
          : t("pagination.range", { from, to })}
      </p>
      <div className="flex items-center gap-1">
        <PageButton disabled={page <= 1 || busy} onClick={() => go(page - 1)} label={t("pagination.prev")}>
          <ChevronLeft className="size-4" aria-hidden />
          <span className="hidden sm:inline">{t("pagination.prev")}</span>
        </PageButton>
        {pages !== undefined ? (
          numbers(page, pages).map((n, i) =>
            n === null ? (
              <span key={`gap-${i}`} className="px-1 text-muted">…</span>
            ) : (
              <PageButton key={n} current={n === page} onClick={() => go(n)} label={t("pagination.page", { page: n })}>
                {n}
              </PageButton>
            ),
          )
        ) : (
          <span className="px-3 font-medium" aria-current="page">
            {t("pagination.page", { page })}
          </span>
        )}
        <PageButton disabled={!canNext || busy} onClick={() => go(page + 1)} label={t("pagination.next")}>
          <span className="hidden sm:inline">{t("pagination.next")}</span>
          <ChevronRight className="size-4" aria-hidden />
        </PageButton>
      </div>
    </nav>
  );
}

/** 1 … 4 5 6 … 12 */
function numbers(page: number, pages: number): (number | null)[] {
  if (pages <= 7) return Array.from({ length: pages }, (_, i) => i + 1);
  const start = Math.max(2, Math.min(page - 1, pages - 3));
  const around = [start, start + 1, start + 2];
  const out: (number | null)[] = [1];
  if (start > 2) out.push(null);
  out.push(...around);
  if (start + 2 < pages - 1) out.push(null);
  out.push(pages);
  return out;
}

function PageButton({
  children,
  label,
  onClick,
  disabled,
  current,
}: {
  children: React.ReactNode;
  label: string;
  onClick: () => void;
  disabled?: boolean;
  current?: boolean;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-current={current ? "page" : undefined}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "inline-flex h-9 min-w-9 items-center justify-center gap-1 rounded-md border px-2.5 font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40",
        current ? "border-brand bg-brand text-white" : "border-line bg-surface hover:bg-canvas",
      )}
    >
      {children}
    </button>
  );
}

/** Props for <Pagination> from a server page and its pager. */
export function serverPagination(
  pager: ReturnType<typeof useCursorPager>,
  data: { items: readonly unknown[]; next_cursor?: string | null } | undefined,
  busy?: boolean,
): PaginationProps {
  const nextCursor = data?.next_cursor ?? null;
  return {
    page: pager.page,
    count: data?.items.length ?? 0,
    hasNext: !!nextCursor,
    onNext: () => nextCursor && pager.next(nextCursor),
    onPrev: pager.prev,
    busy,
  };
}

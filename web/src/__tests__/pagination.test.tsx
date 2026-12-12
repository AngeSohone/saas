import "@/i18n";

import { act, render, renderHook, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { Pagination, serverPagination, useCursorPager, usePaged } from "@/components/pagination";

const rows = Array.from({ length: 23 }, (_, i) => i + 1);

describe("usePaged (lists held in memory)", () => {
  it("shows 10 rows per page and restarts at page 1 when the filter changes", () => {
    const { result, rerender } = renderHook(({ items, q }) => usePaged(items, q), { initialProps: { items: rows, q: "" } });
    expect(result.current.items).toEqual(rows.slice(0, 10));
    expect(result.current.pagination).toMatchObject({ page: 1, pages: 3, total: 23 });
    act(() => result.current.pagination.onPage(3));
    expect(result.current.items).toEqual([21, 22, 23]);
    rerender({ items: rows.slice(0, 12), q: "x" });
    expect(result.current.pagination.page).toBe(1);
  });
});

describe("useCursorPager (server pages)", () => {
  it("goes forward with next_cursor and back through the cursors it saw", () => {
    const { result, rerender } = renderHook(({ f }) => useCursorPager(f), { initialProps: { f: { s: "draft" } } });
    expect(result.current).toMatchObject({ cursor: undefined, page: 1 });
    act(() => result.current.next("c1"));
    act(() => result.current.next("c2"));
    expect(result.current).toMatchObject({ cursor: "c2", page: 3 });
    act(() => result.current.prev());
    expect(result.current).toMatchObject({ cursor: "c1", page: 2 });
    rerender({ f: { s: "received" } });
    expect(result.current).toMatchObject({ cursor: undefined, page: 1 });
  });

  it("offers next only when the server returned a cursor", () => {
    const pager = { cursor: "c1", page: 2, next: () => {}, prev: () => {} };
    expect(serverPagination(pager, { items: rows.slice(0, 10), next_cursor: "c2" })).toMatchObject({ page: 2, count: 10, hasNext: true });
    expect(serverPagination(pager, { items: rows.slice(0, 3), next_cursor: null }).hasNext).toBe(false);
  });
});

describe("Pagination", () => {
  it("is hidden when everything fits on one page", () => {
    const { container } = render(<Pagination page={1} pages={1} count={4} total={4} onPage={() => {}} />);
    expect(container.innerHTML).toBe("");
  });

  it("shows the range and moves between pages", async () => {
    const seen: number[] = [];
    render(<Pagination page={2} pages={12} count={10} total={115} onPage={(p) => seen.push(p)} />);
    expect(screen.getByText("Lignes 11–20 sur 115")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Page 2" }).getAttribute("aria-current")).toBe("page");
    await userEvent.click(screen.getByRole("button", { name: "Suivant" }));
    await userEvent.click(screen.getByRole("button", { name: "Page 12" }));
    expect(seen).toEqual([3, 12]);
  });
});

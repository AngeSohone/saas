import { formatMoney } from "@gnango/api-client";
import { Search } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  Pagination,
  serverPagination,
  useCursorPager,
} from "@/components/pagination";
import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  ErrorBanner,
  Input,
  PageHeader,
  Spinner,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { locale } from "@/i18n";
import { useAdminCustomer, useAdminCustomers } from "@/lib/sales-queries";
import { useDebounced } from "@/lib/use-debounced";
import { countryName } from "@/pages/admin/shops";

function place(c: { city?: string | null; country?: string | null }): string {
  return [c.city, c.country ? countryName(c.country, locale()) : null]
    .filter(Boolean)
    .join(", ");
}

/**
 * Platform admins: the customers of every shop. Each shop keeps its own record of a customer; the same
 * person (same phone number) can appear in several shops, which the detail shows.
 */
export function AdminCustomersPage() {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const query = useDebounced(q.trim(), 250);
  const pager = useCursorPager(query);
  const customers = useAdminCustomers(query, pager.cursor);
  const [open, setOpen] = useState<string | null>(null);
  const detail = useAdminCustomer(open);

  return (
    <>
      <PageHeader
        title={t("admin.customers.title")}
        subtitle={t("admin.customers.subtitle")}
      />
      <div className="relative mb-4 max-w-md">
        <Search
          className="pointer-events-none absolute left-3 top-3.5 size-4 text-muted"
          aria-hidden
        />
        <Input
          aria-label={t("customers.search")}
          placeholder={t("customers.search")}
          className="pl-9"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      <ErrorBanner
        error={customers.error}
        onRetry={() => void customers.refetch()}
      />
      {customers.isLoading ? (
        <Spinner />
      ) : !customers.data?.items.length && pager.page === 1 ? (
        <EmptyState>{t("common.noResults")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("storefront.name")}</Th>
              <Th>{t("admin.customers.shop")}</Th>
              <Th>{t("receipt.phone")}</Th>
              <Th className="hidden md:table-cell">{t("customers.email")}</Th>
              <Th className="hidden lg:table-cell">
                {t("customers.location")}
              </Th>
              <Th className="text-right">{t("customers.orders")}</Th>
              <Th className="hidden text-right lg:table-cell">
                {t("customers.spent")}
              </Th>
            </tr>
          </thead>
          <tbody>
            {(customers.data?.items ?? []).map((c) => (
              <tr key={c.id} className="hover:bg-canvas">
                <Td>
                  <button
                    type="button"
                    className="font-medium text-brand-dark hover:underline"
                    onClick={() => setOpen(c.id)}
                  >
                    {c.name}
                  </button>
                </Td>
                <Td>{c.shop_name}</Td>
                <Td className="tabular-nums">{c.phone}</Td>
                <Td className="hidden md:table-cell">{c.email ?? "—"}</Td>
                <Td className="hidden lg:table-cell">{place(c) || "—"}</Td>
                <Td className="text-right tabular-nums">{c.orders_count}</Td>
                <Td className="hidden text-right tabular-nums lg:table-cell">
                  {formatMoney(c.total_spent ?? null, locale())}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        {...serverPagination(
          pager,
          customers.data,
          customers.isPlaceholderData,
        )}
      />
      {open && (
        <Dialog
          open
          onClose={() => setOpen(null)}
          title={detail.data?.name ?? t("admin.customers.title")}
          footer={
            <Button variant="secondary" onClick={() => setOpen(null)}>
              {t("common.close")}
            </Button>
          }
        >
          {detail.isLoading || !detail.data ? (
            <Spinner />
          ) : (
            <div className="flex flex-col gap-4 text-sm">
              <dl className="grid grid-cols-[8rem_1fr] gap-y-1">
                <dt className="text-muted">{t("admin.customers.shop")}</dt>
                <dd className="font-medium">{detail.data.shop_name}</dd>
                <dt className="text-muted">{t("receipt.phone")}</dt>
                <dd className="font-medium tabular-nums">
                  {detail.data.phone}
                </dd>
                <dt className="text-muted">{t("customers.email")}</dt>
                <dd className="font-medium">{detail.data.email ?? "—"}</dd>
                <dt className="text-muted">{t("customers.location")}</dt>
                <dd className="font-medium">{place(detail.data) || "—"}</dd>
              </dl>
              <div>
                <p className="mb-1 font-medium">
                  {t("admin.customers.otherShops")}
                </p>
                {detail.data.other_shops.length === 0 ? (
                  <p className="text-muted">{t("admin.customers.onlyHere")}</p>
                ) : (
                  <ul className="flex flex-col gap-1">
                    {detail.data.other_shops.map((o) => (
                      <li key={o.id} className="flex items-center gap-2">
                        <Badge tone="brand">{o.shop_name}</Badge>
                        <span>
                          {o.name} · {o.orders_count}{" "}
                          {t("customers.orders").toLowerCase()} ·{" "}
                          {formatMoney(o.total_spent ?? null, locale())}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </Dialog>
      )}
    </>
  );
}

import { formatMoney, type SupplyStatus } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { Plus } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { PAGE_SIZE, Pagination, serverPagination, useCursorPager } from "@/components/pagination";
import { Badge, Button, EmptyState, ErrorBanner, PageHeader, Select, Spinner, Table, Td, Th } from "@/components/ui";
import { locale } from "@/i18n";
import { useProviderNames, useSupplies } from "@/lib/queries";
import { formatDate } from "@/lib/utils";
import { useShop } from "@/shop";

const STATUSES: SupplyStatus[] = ["draft", "ordered", "partially_received", "received", "cancelled"];
export const STATUS_TONE: Record<SupplyStatus, "neutral" | "brand" | "warning" | "danger"> = {
  draft: "neutral", ordered: "warning", partially_received: "warning", received: "brand", cancelled: "danger",
};

export function SuppliesPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const [status, setStatus] = useState<SupplyStatus | "">("");
  const pager = useCursorPager(status);
  const supplies = useSupplies({ status: status || undefined, limit: PAGE_SIZE, cursor: pager.cursor });
  const providerNames = useProviderNames();

  return (
    <>
      <PageHeader
        title={t("supplies.title")}
        actions={
          shop.can("inventory.supply.write") && (
            <Link to="/supplies/new">
              <Button>
                <Plus className="size-4" aria-hidden />
                {t("supplies.new")}
              </Button>
            </Link>
          )
        }
      />
      <Select aria-label={t("common.status")} className="mb-4 w-56" value={status} onChange={(e) => setStatus(e.target.value as SupplyStatus | "")}>
        <option value="">{t("common.all")}</option>
        {STATUSES.map((s) => (
          <option key={s} value={s}>
            {t(`supplies.status.${s}`)}
          </option>
        ))}
      </Select>
      <ErrorBanner error={supplies.error} onRetry={() => void supplies.refetch()} />
      {supplies.isLoading ? (
        <Spinner />
      ) : !supplies.data?.items.length && pager.page === 1 ? (
        <EmptyState>{t("supplies.empty")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("supplies.provider")}</Th>
              <Th className="hidden md:table-cell">{t("supplies.reference")}</Th>
              <Th>{t("common.status")}</Th>
              <Th className="hidden md:table-cell">{t("supplies.lines")}</Th>
              <Th className="text-right">{t("common.total")}</Th>
              <Th className="hidden lg:table-cell">{t("supplies.received")}</Th>
            </tr>
          </thead>
          <tbody>
            {(supplies.data?.items ?? []).map((s) => (
              <tr key={s.id} className="hover:bg-canvas">
                <Td>
                  <Link to="/supplies/$supplyId" params={{ supplyId: s.id }} className="font-medium text-brand-dark hover:underline">
                    {s.provider_id ? providerNames.get(s.provider_id) ?? "…" : t("supplies.noProvider")}
                  </Link>
                </Td>
                <Td className="hidden md:table-cell">{s.reference ?? "—"}</Td>
                <Td>
                  <Badge tone={STATUS_TONE[s.status]}>{t(`supplies.status.${s.status}`)}</Badge>
                </Td>
                <Td className="hidden md:table-cell">{s.lines.length}</Td>
                <Td className="text-right tabular-nums">{formatMoney(s.total, locale())}</Td>
                <Td className="hidden lg:table-cell">{formatDate(s.received_at, locale())}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination {...serverPagination(pager, supplies.data, supplies.isPlaceholderData)} />
    </>
  );
}

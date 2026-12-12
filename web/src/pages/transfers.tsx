import { formatMoney } from "@gnango/api-client";
import { ArrowRight, Plus } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  Pagination,
  serverPagination,
  useCursorPager,
} from "@/components/pagination";
import { useToast } from "@/components/toast";
import {
  Button,
  Dialog,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { locale } from "@/i18n";
import {
  useCreateTransfer,
  useLocations,
  useStock,
  useTransfers,
} from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";
import { useShop } from "@/shop";

/** Transfers between the shop's locations (boutique, dépôt…): stock and its cost move together. */
export function TransfersPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const pager = useCursorPager([]);
  const transfers = useTransfers(pager.cursor);
  const locations = useLocations();
  const names = new Map((locations.data ?? []).map((l) => [l.id, l.name]));
  const [creating, setCreating] = useState(false);
  const showCost = shop.can("catalog.cost.read");

  return (
    <>
      <PageHeader
        title={t("transfers.title")}
        subtitle={t("transfers.subtitle")}
        actions={
          shop.can("inventory.stock.transfer") && (
            <Button
              onClick={() => setCreating(true)}
              disabled={(locations.data?.length ?? 0) < 2}
              title={
                (locations.data?.length ?? 0) < 2
                  ? t("transfers.needTwoLocations")
                  : undefined
              }
            >
              <Plus className="size-4" aria-hidden />
              {t("transfers.new")}
            </Button>
          )
        }
      />
      {locations.data && locations.data.length < 2 && (
        <p className="mb-4 text-sm text-muted">
          {t("transfers.needTwoLocations")}
        </p>
      )}
      <ErrorBanner
        error={transfers.error}
        onRetry={() => void transfers.refetch()}
      />
      {transfers.isLoading ? (
        <Spinner />
      ) : !transfers.data?.items.length && pager.page === 1 ? (
        <EmptyState>{t("transfers.empty")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("transfers.date")}</Th>
              <Th>{t("transfers.route")}</Th>
              <Th className="hidden md:table-cell">{t("transfers.items")}</Th>
              <Th className="text-right">{t("transfers.units")}</Th>
              {showCost && (
                <Th className="hidden text-right lg:table-cell">
                  {t("stock.value")}
                </Th>
              )}
            </tr>
          </thead>
          <tbody>
            {(transfers.data?.items ?? []).map((tr) => (
              <tr key={tr.id}>
                <Td className="whitespace-nowrap">
                  {formatDateTime(tr.occurred_at, locale())}
                </Td>
                <Td>
                  <span className="inline-flex items-center gap-1.5">
                    {names.get(tr.from_location_id)}
                    <ArrowRight
                      className="size-3.5 text-muted"
                      aria-label={t("transfers.to")}
                    />
                    {names.get(tr.to_location_id)}
                  </span>
                  {tr.note && (
                    <span className="block text-xs text-muted">{tr.note}</span>
                  )}
                </Td>
                <Td className="hidden text-sm md:table-cell">
                  {tr.lines.map((l) => `${l.label} × ${l.quantity}`).join(", ")}
                </Td>
                <Td className="text-right tabular-nums">{tr.units}</Td>
                {showCost && (
                  <Td className="hidden text-right tabular-nums lg:table-cell">
                    {transferValue(tr.lines)}
                  </Td>
                )}
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        {...serverPagination(
          pager,
          transfers.data,
          transfers.isPlaceholderData,
        )}
      />
      {creating && <TransferDialog onClose={() => setCreating(false)} />}
    </>
  );
}

function transferValue(
  lines: {
    quantity: number;
    unit_cost: { amount: number; currency: string } | null;
  }[],
) {
  const costs = lines.filter((l) => l.unit_cost);
  if (!costs.length) return "—";
  const amount = costs.reduce(
    (sum, l) => sum + l.unit_cost!.amount * l.quantity,
    0,
  );
  return formatMoney(
    { amount, currency: costs[0]!.unit_cost!.currency } as Parameters<
      typeof formatMoney
    >[0],
    locale(),
  );
}

function TransferDialog({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const locations = useLocations();
  const create = useCreateTransfer();
  const all = locations.data ?? [];
  const [from, setFrom] = useState(
    all.find((l) => l.is_default)?.id ?? all[0]?.id ?? "",
  );
  const [to, setTo] = useState(all.find((l) => l.id !== from)?.id ?? "");
  const [note, setNote] = useState("");
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const stock = useStock({ location_id: from || undefined, limit: 200 });
  const items = (stock.data?.items ?? []).filter((i) => i.available > 0);
  const lines = items
    .map((i) => ({ item: i, quantity: Number(quantities[i.variant_id] || 0) }))
    .filter((l) => l.quantity !== 0);
  const valid =
    from &&
    to &&
    from !== to &&
    lines.length > 0 &&
    lines.every(
      (l) =>
        Number.isInteger(l.quantity) &&
        l.quantity > 0 &&
        l.quantity <= l.item.available,
    );

  return (
    <Dialog
      open
      onClose={onClose}
      title={t("transfers.new")}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button
            loading={create.isPending}
            disabled={!valid}
            onClick={() =>
              create.mutate(
                {
                  from_location_id: from,
                  to_location_id: to,
                  note: note.trim() || null,
                  lines: lines.map((l) => ({
                    variant_id: l.item.variant_id,
                    quantity: l.quantity,
                  })),
                },
                {
                  onSuccess: () => {
                    toast(t("transfers.done"));
                    onClose();
                  },
                },
              )
            }
          >
            {t("transfers.submit")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <ErrorBanner error={create.error} />
        <div className="grid grid-cols-2 gap-3">
          <Field label={t("transfers.from")}>
            {(p) => (
              <Select
                {...p}
                value={from}
                onChange={(e) => {
                  setFrom(e.target.value);
                  setQuantities({});
                  if (e.target.value === to) setTo("");
                }}
              >
                {all.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label={t("transfers.toLabel")}>
            {(p) => (
              <Select {...p} value={to} onChange={(e) => setTo(e.target.value)}>
                <option value="" disabled>
                  —
                </option>
                {all
                  .filter((l) => l.id !== from)
                  .map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.name}
                    </option>
                  ))}
              </Select>
            )}
          </Field>
        </div>
        {stock.isLoading ? (
          <Spinner />
        ) : !items.length ? (
          <p className="text-sm text-muted">{t("transfers.nothingHere")}</p>
        ) : (
          <div className="flex max-h-72 flex-col gap-2 overflow-y-auto pr-1">
            {items.map((i) => (
              <label
                key={i.id}
                className="grid grid-cols-[1fr_6rem] items-center gap-3 text-sm"
              >
                <span>
                  {i.label || i.variant_id.slice(0, 8)}
                  <span className="block text-xs text-muted">
                    {t("stock.available")} : {i.available}
                  </span>
                </span>
                <Input
                  type="number"
                  min={0}
                  max={i.available}
                  step={1}
                  placeholder="0"
                  value={quantities[i.variant_id] ?? ""}
                  onChange={(e) =>
                    setQuantities((q) => ({
                      ...q,
                      [i.variant_id]: e.target.value,
                    }))
                  }
                />
              </label>
            ))}
          </div>
        )}
        <Field label={t("stock.note")} optional>
          {(p) => (
            <Input
              {...p}
              maxLength={500}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          )}
        </Field>
      </div>
    </Dialog>
  );
}

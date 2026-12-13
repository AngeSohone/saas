import { formatMoney, newUuid, type StockItem } from "@gnango/api-client";
import { Plus, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  buildSlices,
  CategoryPie,
  OTHERS,
  UNCATEGORIZED,
} from "@/components/category-pie";
import { useToast } from "@/components/toast";
import {
  PAGE_SIZE,
  Pagination,
  serverPagination,
  useCursorPager,
  usePaged,
} from "@/components/pagination";
import {
  Badge,
  Button,
  Card,
  CardTitle,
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
  useAdjustStock,
  useCategories,
  useCreateLocation,
  useLocations,
  useMovements,
  useStock,
  useStockByCategory,
  useValuation,
} from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";
import { useShop } from "@/shop";

export function StockPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const [lowOnly, setLowOnly] = useState(false);
  const [locationId, setLocationId] = useState("");
  const [category, setCategory] = useState<string | null>(null);
  const [adjusting, setAdjusting] = useState<StockItem | null>(null);
  const pager = useCursorPager([lowOnly, locationId, category]);
  const filters = {
    low_only: lowOnly || undefined,
    location_id: locationId || undefined,
  };
  const stock = useStock({
    ...filters,
    category_id: category ?? undefined,
    limit: PAGE_SIZE,
    cursor: pager.cursor,
  });
  const byCategory = useStockByCategory(filters);
  const baseline = useStockByCategory({}); // colours stay with their category whatever the filters
  const categories = useCategories();
  const slices = useMemo(() => {
    const names = new Map((categories.data ?? []).map((c) => [c.id, c.name]));
    const name = (key: string) =>
      key === UNCATEGORIZED
        ? t("stock.byCategory.uncategorized")
        : key === OTHERS
          ? t("stock.byCategory.others")
          : (names.get(key) ?? t("stock.byCategory.unknown"));
    return buildSlices(baseline.data ?? [], byCategory.data ?? [], name);
  }, [baseline.data, byCategory.data, categories.data, t]);
  const categoryName = slices.find((s) => s.key === category)?.name;
  const locations = useLocations();
  const names = new Map((locations.data ?? []).map((l) => [l.id, l.name]));
  const showCost = shop.can("catalog.cost.read");

  return (
    <>
      <PageHeader title={t("stock.title")} />
      <ValuationTiles />
      <div className="mb-4 flex flex-wrap items-center gap-4">
        <Select
          aria-label={t("stock.location")}
          className="w-56"
          value={locationId}
          onChange={(e) => setLocationId(e.target.value)}
        >
          <option value="">{t("common.all")}</option>
          {locations.data?.map((l) => (
            <option key={l.id} value={l.id}>
              {l.name}
            </option>
          ))}
        </Select>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={lowOnly}
            onChange={(e) => setLowOnly(e.target.checked)}
          />
          {t("stock.lowOnly")}
        </label>
      </div>
      <ErrorBanner
        error={byCategory.error}
        onRetry={() => void byCategory.refetch()}
      />
      {slices.length > 0 && (
        <Card className="mb-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle>{t("stock.byCategory.title")}</CardTitle>
              <p className="text-sm text-muted">
                {category
                  ? t("stock.byCategory.filtered", { name: categoryName ?? "" })
                  : t("stock.byCategory.hint")}
              </p>
            </div>
            {category && (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => setCategory(null)}
              >
                <RotateCcw className="size-4" aria-hidden />
                {t("stock.byCategory.showAll")}
              </Button>
            )}
          </div>
          <CategoryPie
            slices={slices}
            selected={category}
            onSelect={(key) => setCategory(key === category ? null : key)}
          />
        </Card>
      )}
      <ErrorBanner error={stock.error} onRetry={() => void stock.refetch()} />
      {stock.isLoading ? (
        <Spinner />
      ) : !stock.data?.items.length && pager.page === 1 ? (
        <EmptyState>
          {category ? t("common.noResults") : t("stock.empty")}
        </EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("products.variant")}</Th>
              <Th className="hidden md:table-cell">{t("stock.location")}</Th>
              <Th className="text-right">{t("stock.onHand")}</Th>
              <Th className="text-right">{t("stock.available")}</Th>
              <Th className="hidden text-right md:table-cell">
                {t("stock.minLevel")}
              </Th>
              {showCost && (
                <Th className="hidden text-right lg:table-cell">
                  {t("stock.value")}
                </Th>
              )}
              {shop.can("inventory.stock.adjust") && <Th />}
            </tr>
          </thead>
          <tbody>
            {(stock.data?.items ?? []).map((item) => (
              <tr key={item.id}>
                <Td>
                  {item.label || item.variant_id.slice(0, 8)}
                  {item.low && (
                    <span className="ml-2">
                      <Badge tone="danger">{t("dashboard.lowStock")}</Badge>
                    </span>
                  )}
                </Td>
                <Td className="hidden md:table-cell">
                  {names.get(item.location_id)}
                </Td>
                <Td className="text-right tabular-nums">{item.on_hand}</Td>
                <Td className="text-right font-medium tabular-nums">
                  {item.available}
                </Td>
                <Td className="hidden text-right tabular-nums md:table-cell">
                  {item.min_level}
                </Td>
                {showCost && (
                  <Td className="hidden text-right tabular-nums lg:table-cell">
                    {formatMoney(item.value ?? null, locale())}
                  </Td>
                )}
                {shop.can("inventory.stock.adjust") && (
                  <Td className="text-right">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => setAdjusting(item)}
                    >
                      {t("stock.adjust")}
                    </Button>
                  </Td>
                )}
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        {...serverPagination(pager, stock.data, stock.isPlaceholderData)}
      />
      {adjusting && (
        <AdjustDialog item={adjusting} onClose={() => setAdjusting(null)} />
      )}
      <div className="mt-8 grid gap-6 lg:grid-cols-2">
        <Locations />
        <RecentMovements names={names} />
      </div>
    </>
  );
}

/** Headline figures: units on hand, units held for unpaid orders, cost value (owners). */
function ValuationTiles() {
  const { t } = useTranslation();
  const valuation = useValuation();
  const v = valuation.data;
  if (!v) return null;
  const tiles = [
    { label: t("stock.kpi.units"), value: v.units.toLocaleString(locale()) },
    {
      label: t("stock.kpi.reserved"),
      value: v.reserved.toLocaleString(locale()),
      hint: t("stock.kpi.reservedHint"),
    },
    { label: t("stock.kpi.lines"), value: v.lines.toLocaleString(locale()) },
    ...(v.value
      ? [
          {
            label: t("stock.kpi.value"),
            value: formatMoney(v.value, locale()),
            hint: t("stock.kpi.valueHint"),
          },
        ]
      : []),
  ];
  return (
    <dl className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
      {tiles.map((tile) => (
        <Card key={tile.label} className="py-3">
          <dt className="text-xs text-muted" title={tile.hint}>
            {tile.label}
          </dt>
          <dd className="text-xl font-semibold tabular-nums">{tile.value}</dd>
        </Card>
      ))}
    </dl>
  );
}

function AdjustDialog({
  item,
  onClose,
}: {
  item: StockItem;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const adjust = useAdjustStock();
  const [quantity, setQuantity] = useState("");
  const [reason, setReason] = useState<"adjustment" | "loss">("adjustment");
  const [note, setNote] = useState("");
  const [key] = useState(newUuid); // one key per dialog: a double submit is applied once
  const qty = Number(quantity);
  const valid =
    Number.isInteger(qty) && qty !== 0 && (reason !== "loss" || qty < 0);

  return (
    <Dialog
      open
      onClose={onClose}
      title={t("stock.adjustTitle", { label: item.label })}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button
            loading={adjust.isPending}
            disabled={!valid}
            onClick={() =>
              adjust.mutate(
                {
                  key,
                  variant_id: item.variant_id,
                  location_id: item.location_id,
                  quantity: qty,
                  reason,
                  note: note || undefined,
                },
                {
                  onSuccess: () => {
                    toast(t("stock.adjusted"));
                    onClose();
                  },
                },
              )
            }
          >
            {t("common.confirm")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <ErrorBanner error={adjust.error} />
        <p className="text-sm text-muted">
          {t("stock.onHand")} : <strong>{item.on_hand}</strong>
        </p>
        <Field label={t("stock.adjustReason")}>
          {(p) => (
            <Select
              {...p}
              value={reason}
              onChange={(e) => setReason(e.target.value as typeof reason)}
            >
              <option value="adjustment">
                {t("stock.reasons.adjustment")}
              </option>
              <option value="loss">{t("stock.reasons.loss")}</option>
            </Select>
          )}
        </Field>
        <Field label={t("stock.adjustQuantity")}>
          {(p) => (
            <Input
              {...p}
              type="number"
              step={1}
              autoFocus
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
          )}
        </Field>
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

function Locations() {
  const { t } = useTranslation();
  const shop = useShop();
  const locations = useLocations();
  const create = useCreateLocation();
  const [name, setName] = useState("");
  return (
    <Card className="flex h-full flex-col">
      <CardTitle>{t("stock.locations")}</CardTitle>
      <ul className="mb-4 flex flex-col gap-1 text-sm">
        {locations.data?.map((l) => (
          <li key={l.id}>
            {l.name}{" "}
            {l.is_default && (
              <span className="text-muted">({t("stock.default")})</span>
            )}
          </li>
        ))}
      </ul>
      {shop.can("inventory.locations.manage") && (
        <form
          className="mt-auto flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate(name, { onSuccess: () => setName("") });
          }}
        >
          <Input
            aria-label={t("stock.newLocation")}
            placeholder={t("stock.newLocation")}
            maxLength={80}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Button
            type="submit"
            variant="secondary"
            loading={create.isPending}
            disabled={!name.trim()}
          >
            <Plus className="size-4" aria-hidden />
          </Button>
        </form>
      )}
      <ErrorBanner error={create.error} />
    </Card>
  );
}

function RecentMovements({ names }: { names: Map<string, string> }) {
  const { t } = useTranslation();
  const movements = useMovements();
  const paged = usePaged(movements.data?.items);
  return (
    <Card className="flex h-full flex-col">
      <CardTitle>{t("stock.movements")}</CardTitle>
      {movements.isLoading ? (
        <Spinner />
      ) : (
        <ul className="flex flex-col divide-y divide-line text-sm">
          {paged.items.map((m) => (
            <li key={m.id} className="flex justify-between gap-3 py-2">
              <span>
                {t(`stock.movementReasons.${m.reason}`)} ·{" "}
                {names.get(m.location_id)}
                <span className="block text-xs text-muted">
                  {formatDateTime(m.occurred_at, locale())}
                </span>
              </span>
              <span
                className={
                  m.quantity > 0
                    ? "font-medium text-success"
                    : "font-medium text-danger"
                }
              >
                {m.quantity > 0 ? `+${m.quantity}` : m.quantity}
              </span>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-auto">
        <Pagination {...paged.pagination} />
      </div>
    </Card>
  );
}

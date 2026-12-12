import {
  formatMoney,
  type StockCount,
  type StockCountLine,
} from "@gnango/api-client";
import { Link, useNavigate } from "@tanstack/react-router";
import { ClipboardCheck, Plus } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  Pagination,
  serverPagination,
  useCursorPager,
} from "@/components/pagination";
import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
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
  useCategories,
  useCount,
  useCountAction,
  useCounts,
  useEnterCounts,
  useLocations,
  useStartCount,
} from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";
import { useShop } from "@/shop";

export const COUNT_TONE: Record<
  StockCount["status"],
  "warning" | "brand" | "neutral"
> = { open: "warning", validated: "brand", cancelled: "neutral" };

/** Stock counts (inventaires): count what is on the shelf, then post only the differences. */
export function CountsPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const pager = useCursorPager([]);
  const counts = useCounts(pager.cursor);
  const locations = useLocations();
  const names = new Map((locations.data ?? []).map((l) => [l.id, l.name]));
  const [starting, setStarting] = useState(false);

  return (
    <>
      <PageHeader
        title={t("counts.title")}
        subtitle={t("counts.subtitle")}
        actions={
          shop.can("inventory.stock.count") && (
            <Button onClick={() => setStarting(true)}>
              <Plus className="size-4" aria-hidden />
              {t("counts.start")}
            </Button>
          )
        }
      />
      <ErrorBanner error={counts.error} onRetry={() => void counts.refetch()} />
      {counts.isLoading ? (
        <Spinner />
      ) : !counts.data?.items.length && pager.page === 1 ? (
        <EmptyState>{t("counts.empty")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("counts.name")}</Th>
              <Th className="hidden md:table-cell">{t("stock.location")}</Th>
              <Th>{t("common.status")}</Th>
              <Th className="text-right">{t("counts.progress")}</Th>
              <Th className="hidden text-right md:table-cell">
                {t("counts.differences")}
              </Th>
              <Th className="hidden lg:table-cell">{t("counts.startedAt")}</Th>
            </tr>
          </thead>
          <tbody>
            {(counts.data?.items ?? []).map((c) => (
              <tr key={c.id} className="hover:bg-canvas">
                <Td>
                  <Link
                    to="/counts/$countId"
                    params={{ countId: c.id }}
                    className="font-medium text-brand-dark hover:underline"
                  >
                    {c.name || t("counts.untitled")}
                  </Link>
                </Td>
                <Td className="hidden md:table-cell">
                  {names.get(c.location_id)}
                </Td>
                <Td>
                  <Badge tone={COUNT_TONE[c.status]}>
                    {t(`counts.status.${c.status}`)}
                  </Badge>
                </Td>
                <Td className="text-right tabular-nums">
                  {c.counted_lines} / {c.total_lines}
                </Td>
                <Td className="hidden text-right tabular-nums md:table-cell">
                  {c.differences}
                </Td>
                <Td className="hidden lg:table-cell">
                  {formatDateTime(c.created_at, locale())}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination
        {...serverPagination(pager, counts.data, counts.isPlaceholderData)}
      />
      {starting && <StartCountDialog onClose={() => setStarting(false)} />}
    </>
  );
}

function StartCountDialog({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const locations = useLocations();
  const categories = useCategories();
  const start = useStartCount();
  const [locationId, setLocationId] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [name, setName] = useState("");

  return (
    <Dialog
      open
      onClose={onClose}
      title={t("counts.start")}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button
            loading={start.isPending}
            onClick={() =>
              start.mutate(
                {
                  name: name.trim(),
                  location_id: locationId || null,
                  category_id: categoryId || null,
                },
                {
                  onSuccess: (count) =>
                    void navigate({
                      to: "/counts/$countId",
                      params: { countId: count.id },
                    }),
                },
              )
            }
          >
            {t("counts.startAction")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <p className="text-sm text-muted">{t("counts.startHint")}</p>
        <ErrorBanner error={start.error} />
        <Field label={t("counts.name")} optional>
          {(p) => (
            <Input
              {...p}
              autoFocus
              maxLength={120}
              placeholder={t("counts.namePlaceholder")}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        <Field label={t("stock.location")}>
          {(p) => (
            <Select
              {...p}
              value={locationId}
              onChange={(e) => setLocationId(e.target.value)}
            >
              <option value="">{t("counts.defaultLocation")}</option>
              {locations.data?.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("stock.byCategory.category")}>
          {(p) => (
            <Select
              {...p}
              value={categoryId}
              onChange={(e) => setCategoryId(e.target.value)}
            >
              <option value="">{t("counts.allCategories")}</option>
              {categories.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
    </Dialog>
  );
}

export function CountDetailPage({ countId }: { countId: string }) {
  const { t } = useTranslation();
  const shop = useShop();
  const toast = useToast();
  const count = useCount(countId);
  const action = useCountAction(count.data);
  const locations = useLocations();
  const [onlyDiff, setOnlyDiff] = useState(false);

  if (count.isLoading) return <Spinner />;
  if (!count.data)
    return (
      <ErrorBanner error={count.error} onRetry={() => void count.refetch()} />
    );
  const c = count.data;
  const open = c.status === "open";
  const canCount = open && shop.can("inventory.stock.count");
  const showCost = shop.can("catalog.cost.read");
  const location = locations.data?.find((l) => l.id === c.location_id)?.name;
  const lines = onlyDiff
    ? c.lines.filter((l) => l.difference !== null && l.difference !== 0)
    : c.lines;

  return (
    <>
      <PageHeader
        title={c.name || t("counts.untitled")}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={COUNT_TONE[c.status]}>
              {t(`counts.status.${c.status}`)}
            </Badge>
            <span>{location}</span>
            <span>· {formatDateTime(c.created_at, locale())}</span>
          </span>
        }
        actions={
          open && (
            <>
              {shop.can("inventory.stock.count") && (
                <Button
                  variant="ghost"
                  loading={action.isPending && action.variables === "cancel"}
                  onClick={() =>
                    confirm(t("counts.cancelConfirm")) &&
                    action.mutate("cancel", {
                      onSuccess: () => toast(t("counts.cancelled")),
                    })
                  }
                >
                  {t("counts.cancel")}
                </Button>
              )}
              {shop.can("inventory.stock.adjust") && (
                <Button
                  disabled={c.counted_lines === 0}
                  loading={action.isPending && action.variables === "validate"}
                  onClick={() =>
                    confirm(
                      t("counts.validateConfirm", { count: c.differences }),
                    ) &&
                    action.mutate("validate", {
                      onSuccess: () => toast(t("counts.validated")),
                    })
                  }
                >
                  <ClipboardCheck className="size-4" aria-hidden />
                  {t("counts.validate")}
                </Button>
              )}
            </>
          )
        }
      />
      <ErrorBanner error={action.error} onRetry={() => void count.refetch()} />
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <Tile
          label={t("counts.progress")}
          value={`${c.counted_lines} / ${c.total_lines}`}
        />
        <Tile label={t("counts.differences")} value={String(c.differences)} />
        {showCost && (
          <Tile
            label={t("counts.differenceValue")}
            value={formatMoney(c.difference_value ?? null, locale())}
          />
        )}
      </div>
      {open && (
        <p className="mb-4 text-sm text-muted">
          {shop.can("inventory.stock.adjust")
            ? t("counts.ownerHint")
            : t("counts.vendorHint")}
        </p>
      )}
      <label className="mb-3 flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={onlyDiff}
          onChange={(e) => setOnlyDiff(e.target.checked)}
        />
        {t("counts.onlyDifferences")}
      </label>
      {!c.lines.length ? (
        <EmptyState>{t("counts.noLines")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("products.variant")}</Th>
              <Th className="text-right">{t("counts.expected")}</Th>
              <Th className="w-32 text-right">{t("counts.counted")}</Th>
              <Th className="text-right">{t("counts.difference")}</Th>
              {showCost && (
                <Th className="hidden text-right md:table-cell">
                  {t("stock.value")}
                </Th>
              )}
            </tr>
          </thead>
          <tbody>
            {lines.map((l) => (
              <CountRow
                key={l.variant_id}
                countId={c.id}
                line={l}
                editable={canCount}
                showCost={showCost}
              />
            ))}
          </tbody>
        </Table>
      )}
    </>
  );
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <Card className="py-3">
      <div className="text-xs text-muted">{label}</div>
      <div className="text-xl font-semibold tabular-nums">{value}</div>
    </Card>
  );
}

/** One counted line: the quantity is saved when the field loses focus (or on Enter). */
function CountRow({
  countId,
  line,
  editable,
  showCost,
}: {
  countId: string;
  line: StockCountLine;
  editable: boolean;
  showCost: boolean;
}) {
  const { t } = useTranslation();
  const enter = useEnterCounts(countId);
  const [value, setValue] = useState(line.counted?.toString() ?? "");
  const parsed = value.trim() === "" ? null : Number(value);
  const valid =
    parsed === null || (Number.isInteger(parsed) && (parsed as number) >= 0);
  const save = () => {
    if (!valid || parsed === line.counted) return;
    enter.mutate([{ variant_id: line.variant_id, counted: parsed }]);
  };
  const diff = line.difference;

  return (
    <tr>
      <Td>{line.label}</Td>
      <Td className="text-right tabular-nums">{line.expected}</Td>
      <Td className="text-right">
        {editable ? (
          <Input
            type="number"
            min={0}
            step={1}
            inputMode="numeric"
            aria-label={t("counts.countedFor", { label: line.label })}
            aria-invalid={!valid || enter.isError}
            className="ml-auto w-24 text-right"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            onBlur={save}
            onKeyDown={(e) => e.key === "Enter" && save()}
          />
        ) : (
          <span className="tabular-nums">{line.counted ?? "—"}</span>
        )}
      </Td>
      <Td
        className={
          diff === null || diff === 0
            ? "text-right tabular-nums text-muted"
            : diff > 0
              ? "text-right font-medium tabular-nums text-success"
              : "text-right font-medium tabular-nums text-danger"
        }
      >
        {diff === null ? "—" : diff > 0 ? `+${diff}` : diff}
      </Td>
      {showCost && (
        <Td className="hidden text-right tabular-nums md:table-cell">
          {line.difference_value
            ? formatMoney(line.difference_value, locale())
            : "—"}
        </Td>
      )}
    </tr>
  );
}

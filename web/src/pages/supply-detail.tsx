import { formatMoney, newUuid, type Supply } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { PackageCheck, Undo2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { SocialPublishCard } from "@/components/social-publish";
import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  Dialog,
  ErrorBanner,
  Input,
  PageHeader,
  Spinner,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { locale } from "@/i18n";
import {
  useProviderNames,
  useReceiveSupply,
  useReturnToProvider,
  useSupply,
  useSupplyAction,
} from "@/lib/queries";
import { formatDateTime } from "@/lib/utils";
import { useShop } from "@/shop";

import { STATUS_TONE } from "./supplies";

const RECEIVABLE = ["draft", "ordered", "partially_received"];

export function SupplyDetailPage({ supplyId }: { supplyId: string }) {
  const { t } = useTranslation();
  const shop = useShop();
  const toast = useToast();
  const supply = useSupply(supplyId);
  const action = useSupplyAction(supply.data);
  const providerNames = useProviderNames();
  const [receiving, setReceiving] = useState(false);
  const [returning, setReturning] = useState(false);

  if (supply.isLoading) return <Spinner />;
  if (!supply.data)
    return (
      <ErrorBanner error={supply.error} onRetry={() => void supply.refetch()} />
    );
  const s = supply.data;

  return (
    <>
      <PageHeader
        title={`${t("supplies.one")} · ${s.provider_id ? (providerNames.get(s.provider_id) ?? "…") : t("supplies.noProvider")}`}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={STATUS_TONE[s.status]}>
              {t(`supplies.status.${s.status}`)}
            </Badge>
            {s.reference && <span>{s.reference}</span>}
            {s.received_at && (
              <span>· {formatDateTime(s.received_at, locale())}</span>
            )}
          </span>
        }
        actions={
          <>
            {s.status === "draft" && shop.can("inventory.supply.write") && (
              <Button
                variant="secondary"
                loading={action.isPending}
                onClick={() => action.mutate("order")}
              >
                {t("supplies.actions.order")}
              </Button>
            )}
            {["draft", "ordered"].includes(s.status) &&
              shop.can("inventory.supply.write") && (
                <Button
                  variant="ghost"
                  onClick={() =>
                    confirm(t("supplies.cancelConfirm")) &&
                    action.mutate("cancel")
                  }
                >
                  {t("supplies.actions.cancel")}
                </Button>
              )}
            {RECEIVABLE.includes(s.status) &&
              shop.can("inventory.supply.receive") && (
                <Button onClick={() => setReceiving(true)}>
                  <PackageCheck className="size-4" aria-hidden />
                  {t("supplies.actions.receive")}
                </Button>
              )}
            {s.lines.some((l) => l.quantity_received > l.quantity_returned) &&
              shop.can("inventory.stock.adjust") && (
                <Button variant="secondary" onClick={() => setReturning(true)}>
                  <Undo2 className="size-4" aria-hidden />
                  {t("supplies.actions.return")}
                </Button>
              )}
          </>
        }
      />
      <ErrorBanner error={action.error} onRetry={() => void supply.refetch()} />
      <div className="grid gap-6 lg:grid-cols-[1fr_18rem]">
        <Table>
          <thead>
            <tr>
              <Th>{t("products.variant")}</Th>
              <Th className="text-right">{t("supplies.ordered")}</Th>
              <Th className="text-right">{t("supplies.received")}</Th>
              {s.lines.some((l) => l.quantity_returned > 0) && (
                <Th className="text-right">{t("supplies.returned")}</Th>
              )}
              <Th className="text-right">{t("supplies.unitCost")}</Th>
            </tr>
          </thead>
          <tbody>
            {s.lines.map((l) => (
              <tr key={l.id}>
                <Td>{l.label}</Td>
                <Td className="text-right tabular-nums">
                  {l.quantity_ordered}
                </Td>
                <Td className="text-right tabular-nums">
                  {l.quantity_received}
                  {l.remaining > 0 && l.quantity_received > 0 && (
                    <span className="text-muted"> / {l.quantity_ordered}</span>
                  )}
                </Td>
                {s.lines.some((x) => x.quantity_returned > 0) && (
                  <Td className="text-right tabular-nums">
                    {l.quantity_returned || "—"}
                  </Td>
                )}
                <Td className="text-right tabular-nums">
                  {formatMoney(l.unit_cost, locale())}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
        <Card>
          <dl className="flex flex-col gap-2 text-sm">
            <Row
              term={t("supplies.subtotal")}
              value={formatMoney(s.subtotal, locale())}
            />
            <Row
              term={t("supplies.fees")}
              value={formatMoney(s.fees, locale())}
            />
            <Row
              term={t("supplies.discount")}
              value={`− ${formatMoney(s.discount, locale())}`}
            />
            <div className="flex justify-between border-t border-line pt-2 text-base font-semibold">
              <dt>{t("common.total")}</dt>
              <dd className="tabular-nums">{formatMoney(s.total, locale())}</dd>
            </div>
          </dl>
          {s.provider_id && (
            <Link
              to="/providers/$providerId"
              params={{ providerId: s.provider_id }}
              className="mt-4 block text-sm text-brand-dark hover:underline"
            >
              {providerNames.get(s.provider_id)}
            </Link>
          )}
          {s.notes && (
            <p className="mt-4 whitespace-pre-line text-sm text-muted">
              {s.notes}
            </p>
          )}
        </Card>
      </div>
      <SocialPublishCard supply={s} />
      {receiving && (
        <ReceiveDialog
          supply={s}
          onClose={() => setReceiving(false)}
          onDone={() => {
            setReceiving(false);
            toast(t("supplies.receivedOk"));
          }}
        />
      )}
      {returning && (
        <ReturnDialog
          supply={s}
          onClose={() => setReturning(false)}
          onDone={() => {
            setReturning(false);
            toast(t("supplies.returnedOk"));
          }}
        />
      )}
    </>
  );
}

function Row({ term, value }: { term: string; value: string }) {
  return (
    <div className="flex justify-between">
      <dt className="text-muted">{term}</dt>
      <dd className="tabular-nums">{value}</dd>
    </div>
  );
}

function ReceiveDialog({
  supply,
  onClose,
  onDone,
}: {
  supply: Supply;
  onClose: () => void;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const receive = useReceiveSupply(supply);
  const [key] = useState(newUuid);
  const open = supply.lines.filter((l) => l.remaining > 0);
  const [quantities, setQuantities] = useState<Record<string, string>>(
    Object.fromEntries(open.map((l) => [l.id, String(l.remaining)])),
  );
  const lines = open.map((l) => ({
    line_id: l.id,
    quantity: Number(quantities[l.id] ?? 0),
  }));
  const valid =
    lines.some((l) => l.quantity > 0) &&
    lines.every(
      (l, i) =>
        Number.isInteger(l.quantity) &&
        l.quantity >= 0 &&
        l.quantity <= open[i]!.remaining,
    );
  const everything = lines.every((l, i) => l.quantity === open[i]!.remaining);

  return (
    <Dialog
      open
      onClose={onClose}
      title={t("supplies.receiveTitle")}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button
            loading={receive.isPending}
            disabled={!valid}
            onClick={() =>
              receive.mutate(
                { key, lines: everything ? undefined : lines },
                { onSuccess: onDone },
              )
            }
          >
            {everything
              ? t("supplies.actions.receiveAll")
              : t("supplies.actions.receive")}
          </Button>
        </>
      }
    >
      <p className="mb-4 text-sm text-muted">{t("supplies.receiveHint")}</p>
      <ErrorBanner error={receive.error} />
      <div className="flex flex-col gap-3">
        {open.map((l) => (
          <label
            key={l.id}
            className="grid grid-cols-[1fr_7rem] items-center gap-3 text-sm"
          >
            <span>
              {l.label}
              <span className="block text-xs text-muted">
                {t("supplies.remaining")} : {l.remaining}
              </span>
            </span>
            <Input
              type="number"
              min={0}
              max={l.remaining}
              value={quantities[l.id]}
              onChange={(e) =>
                setQuantities((q) => ({ ...q, [l.id]: e.target.value }))
              }
            />
          </label>
        ))}
      </div>
    </Dialog>
  );
}

/** Send received goods back to the provider (damaged, wrong item…): they leave the stock at their cost. */
function ReturnDialog({
  supply,
  onClose,
  onDone,
}: {
  supply: Supply;
  onClose: () => void;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const back = useReturnToProvider(supply);
  const returnable = supply.lines
    .map((l) => ({ line: l, max: l.quantity_received - l.quantity_returned }))
    .filter((x) => x.max > 0);
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const lines = returnable
    .map((x) => ({ ...x, quantity: Number(quantities[x.line.id] || 0) }))
    .filter((x) => x.quantity !== 0);
  const valid =
    lines.length > 0 &&
    lines.every(
      (x) =>
        Number.isInteger(x.quantity) && x.quantity > 0 && x.quantity <= x.max,
    );

  return (
    <Dialog
      open
      onClose={onClose}
      title={t("supplies.returnTitle")}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button
            loading={back.isPending}
            disabled={!valid}
            onClick={() =>
              back.mutate(
                {
                  reason: reason.trim() || null,
                  lines: lines.map((x) => ({
                    line_id: x.line.id,
                    quantity: x.quantity,
                  })),
                },
                { onSuccess: onDone },
              )
            }
          >
            {t("supplies.actions.return")}
          </Button>
        </>
      }
    >
      <p className="mb-4 text-sm text-muted">{t("supplies.returnHint")}</p>
      <ErrorBanner error={back.error} />
      <div className="flex flex-col gap-3">
        {returnable.map(({ line, max }) => (
          <label
            key={line.id}
            className="grid grid-cols-[1fr_7rem] items-center gap-3 text-sm"
          >
            <span>
              {line.label}
              <span className="block text-xs text-muted">
                {t("supplies.returnable")} : {max}
              </span>
            </span>
            <Input
              type="number"
              min={0}
              max={max}
              step={1}
              placeholder="0"
              value={quantities[line.id] ?? ""}
              onChange={(e) =>
                setQuantities((q) => ({ ...q, [line.id]: e.target.value }))
              }
            />
          </label>
        ))}
        <label className="flex flex-col gap-1 text-sm">
          {t("supplies.returnReason")}
          <Input
            maxLength={500}
            placeholder={t("supplies.returnReasonPlaceholder")}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
      </div>
    </Dialog>
  );
}

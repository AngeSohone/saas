import { type Customer, formatMoney, type Socials } from "@gnango/api-client";
import { Link, useNavigate } from "@tanstack/react-router";
import { MessageCircle, Phone, Plus, Search } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { waNumber } from "@/components/new-sale";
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
  CardTitle,
  Dialog,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Spinner,
  Table,
  Td,
  Textarea,
  Th,
} from "@/components/ui";
import { locale } from "@/i18n";
import { fieldError } from "@/lib/errors";
import {
  type CustomerInput,
  useCreateCustomer,
  useCustomer,
  useCustomers,
  useOrders,
  useRequestWhatsAppConsent,
  useSetWhatsAppConsent,
  useUpdateCustomer,
} from "@/lib/sales-queries";
import { useDebounced } from "@/lib/use-debounced";
import { formatDate, formatDateTime } from "@/lib/utils";
import { useShop } from "@/shop";

import { ORDER_TONE } from "./sales";

const NETWORKS = ["facebook", "instagram", "whatsapp", "tiktok"] as const;

function SocialBadges({ socials }: { socials: Socials }) {
  const { t } = useTranslation();
  const present = NETWORKS.filter((n) => socials[n]);
  if (!present.length) return <span className="text-muted">—</span>;
  return (
    <span className="flex flex-wrap gap-1">
      {present.map((n) => (
        <Badge key={n}>
          {t(`salesChannels.${n}`)} · {socials[n]}
        </Badge>
      ))}
    </span>
  );
}

/** Le carnet clients: one customer per phone number, filled by every order and sale. */
export function CustomersPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const [q, setQ] = useState("");
  const query = useDebounced(q.trim(), 250);
  const pager = useCursorPager(query);
  const customers = useCustomers(query, pager.cursor);
  const [creating, setCreating] = useState(false);

  return (
    <>
      <PageHeader
        title={t("customers.title")}
        subtitle={t("customers.subtitle")}
        actions={
          shop.can("sales.customers.write") && (
            <Button onClick={() => setCreating(true)}>
              <Plus className="size-4" aria-hidden />
              {t("customers.new")}
            </Button>
          )
        }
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
        <EmptyState>
          {query ? t("common.noResults") : t("customers.empty")}
        </EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("storefront.name")}</Th>
              <Th>{t("receipt.phone")}</Th>
              <Th className="hidden md:table-cell">{t("customers.socials")}</Th>
              <Th className="text-right">{t("customers.orders")}</Th>
              <Th className="hidden text-right lg:table-cell">
                {t("customers.spent")}
              </Th>
              <Th className="hidden lg:table-cell">{t("customers.last")}</Th>
            </tr>
          </thead>
          <tbody>
            {(customers.data?.items ?? []).map((c) => (
              <tr key={c.id} className="hover:bg-canvas">
                <Td>
                  <Link
                    to="/customers/$customerId"
                    params={{ customerId: c.id }}
                    className="font-medium text-brand-dark hover:underline"
                  >
                    {c.name}
                  </Link>
                </Td>
                <Td className="tabular-nums">{c.phone}</Td>
                <Td className="hidden md:table-cell">
                  <SocialBadges socials={c.socials} />
                </Td>
                <Td className="text-right tabular-nums">{c.orders_count}</Td>
                <Td className="hidden text-right tabular-nums lg:table-cell">
                  {formatMoney(c.total_spent ?? null, locale())}
                </Td>
                <Td className="hidden lg:table-cell">
                  {formatDate(c.last_purchase_at, locale())}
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
      {creating && <CustomerDialog onClose={() => setCreating(false)} />}
    </>
  );
}

/** Create (with phone) or edit (phone fixed: it is the customer's key). */
function CustomerDialog({
  customer,
  onClose,
}: {
  customer?: Customer;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const navigate = useNavigate();
  const create = useCreateCustomer();
  const update = useUpdateCustomer(customer);
  const mutation = customer ? update : create;
  const [phone, setPhone] = useState("");
  const [name, setName] = useState(customer?.name ?? "");
  const [email, setEmail] = useState(customer?.email ?? "");
  const [notes, setNotes] = useState(customer?.notes ?? "");
  const [socials, setSocials] = useState<Socials>(customer?.socials ?? {});
  const body: CustomerInput = {
    name: name.trim(),
    email: email.trim() || null,
    notes: notes.trim() || null,
    socials: Object.fromEntries(
      NETWORKS.map((n) => [n, socials[n]?.trim() || null]),
    ) as Socials,
  };
  const valid = name.trim() && (customer || phone.trim().length >= 6);
  const save = () =>
    customer
      ? update.mutate(body, {
          onSuccess: () => {
            toast(t("customers.saved"));
            onClose();
          },
        })
      : create.mutate(
          { ...body, phone: phone.trim() },
          {
            onSuccess: (c) => {
              toast(t("customers.saved"));
              void navigate({
                to: "/customers/$customerId",
                params: { customerId: c.id },
              });
            },
          },
        );

  return (
    <Dialog
      open
      onClose={onClose}
      title={customer ? t("customers.edit") : t("customers.new")}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button loading={mutation.isPending} disabled={!valid} onClick={save}>
            {t("common.save")}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        {!customer && (
          <Field
            label={t("storefront.phone")}
            error={fieldError(create.error, "phone")}
          >
            {(p) => (
              <Input
                {...p}
                type="tel"
                inputMode="tel"
                autoFocus
                maxLength={30}
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
            )}
          </Field>
        )}
        <Field label={t("storefront.name")}>
          {(p) => (
            <Input
              {...p}
              maxLength={120}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        <Field label={t("customers.email")} optional>
          {(p) => (
            <Input
              {...p}
              type="email"
              maxLength={200}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          )}
        </Field>
        {NETWORKS.map((n) => (
          <Field key={n} label={t(`salesChannels.${n}`)} optional>
            {(p) => (
              <Input
                {...p}
                maxLength={200}
                placeholder={n === "whatsapp" ? "" : "@"}
                value={socials[n] ?? ""}
                onChange={(e) =>
                  setSocials((s) => ({ ...s, [n]: e.target.value }))
                }
              />
            )}
          </Field>
        ))}
        <Field label={t("customers.notes")} optional className="sm:col-span-2">
          {(p) => (
            <Textarea
              {...p}
              rows={3}
              maxLength={2000}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          )}
        </Field>
      </div>
      <ErrorBanner error={mutation.error} />
    </Dialog>
  );
}

export function CustomerDetailPage({ customerId }: { customerId: string }) {
  const { t } = useTranslation();
  const shop = useShop();
  const customer = useCustomer(customerId);
  const pager = useCursorPager(customerId);
  const orders = useOrders({ customer_id: customerId, cursor: pager.cursor });
  const [editing, setEditing] = useState(false);
  if (customer.isLoading) return <Spinner />;
  if (!customer.data)
    return (
      <ErrorBanner
        error={customer.error}
        onRetry={() => void customer.refetch()}
      />
    );
  const c = customer.data;

  return (
    <>
      <PageHeader
        title={c.name}
        subtitle={t("customers.since", {
          date: formatDate(c.created_at, locale()),
        })}
        actions={
          <>
            <a href={`tel:${c.phone}`}>
              <Button variant="secondary">
                <Phone className="size-4" aria-hidden />
                {t("customers.call")}
              </Button>
            </a>
            <a
              href={`https://wa.me/${waNumber(c.socials.whatsapp && /^\+?\d[\d\s]+$/.test(c.socials.whatsapp) ? c.socials.whatsapp : c.phone)}`}
              target="_blank"
              rel="noreferrer"
            >
              <Button variant="secondary">
                <MessageCircle className="size-4" aria-hidden />
                WhatsApp
              </Button>
            </a>
            {shop.can("sales.customers.write") && (
              <Button onClick={() => setEditing(true)}>
                {t("common.edit")}
              </Button>
            )}
          </>
        }
      />
      <div className="mb-6 grid gap-3 sm:grid-cols-3">
        <Card className="py-3">
          <div className="text-xs text-muted">{t("customers.orders")}</div>
          <div className="text-xl font-semibold tabular-nums">
            {c.orders_count}
          </div>
        </Card>
        <Card className="py-3">
          <div className="text-xs text-muted">{t("customers.spent")}</div>
          <div className="text-xl font-semibold tabular-nums">
            {formatMoney(c.total_spent ?? null, locale())}
          </div>
        </Card>
        <Card className="py-3">
          <div className="text-xs text-muted">{t("customers.last")}</div>
          <div className="text-xl font-semibold">
            {formatDate(c.last_purchase_at, locale()) || "—"}
          </div>
        </Card>
      </div>
      <div className="grid gap-6 lg:grid-cols-[20rem_1fr]">
        <Card>
          <dl className="flex flex-col gap-3 text-sm">
            <div>
              <dt className="text-muted">{t("receipt.phone")}</dt>
              <dd className="font-medium tabular-nums">{c.phone}</dd>
            </div>
            {c.email && (
              <div>
                <dt className="text-muted">{t("customers.email")}</dt>
                <dd className="font-medium">{c.email}</dd>
              </div>
            )}
            {(c.city || c.country) && (
              <div>
                <dt className="text-muted">{t("customers.location")}</dt>
                <dd className="font-medium">
                  {[
                    c.city,
                    c.country
                      ? (new Intl.DisplayNames([locale()], {
                          type: "region",
                        }).of(c.country) ?? c.country)
                      : null,
                  ]
                    .filter(Boolean)
                    .join(", ")}
                </dd>
              </div>
            )}
            <WhatsAppConsentRow customer={c} />
            <div>
              <dt className="mb-1 text-muted">{t("customers.socials")}</dt>
              <dd>
                <SocialBadges socials={c.socials} />
              </dd>
            </div>
            {c.notes && (
              <div>
                <dt className="text-muted">{t("customers.notes")}</dt>
                <dd className="whitespace-pre-line">{c.notes}</dd>
              </div>
            )}
          </dl>
        </Card>
        <Card>
          <CardTitle>{t("customers.history")}</CardTitle>
          <ErrorBanner error={orders.error} />
          {orders.isLoading ? (
            <Spinner />
          ) : !orders.data?.items.length ? (
            <p className="text-sm text-muted">{t("customers.noOrders")}</p>
          ) : (
            <ul className="flex flex-col divide-y divide-line text-sm">
              {orders.data.items.map((o) => (
                <li key={o.id} className="flex justify-between gap-3 py-2">
                  <span>
                    <Link
                      to="/orders/$orderId"
                      params={{ orderId: o.id }}
                      className="font-medium text-brand-dark hover:underline"
                    >
                      {o.number}
                    </Link>{" "}
                    · {t(`salesChannels.${o.channel}`)}
                    <span className="block text-xs text-muted">
                      {formatDateTime(o.created_at, locale())} ·{" "}
                      {o.lines
                        .map((l) => `${l.label} × ${l.quantity}`)
                        .join(", ")}
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    <span className="tabular-nums">
                      {formatMoney(o.total, locale())}
                    </span>
                    <Badge tone={ORDER_TONE[o.status]}>
                      {t(`orders.status.${o.status}`)}
                    </Badge>
                  </span>
                </li>
              ))}
            </ul>
          )}
          <Pagination
            {...serverPagination(pager, orders.data, orders.isPlaceholderData)}
          />
        </Card>
      </div>
      {editing && (
        <CustomerDialog customer={c} onClose={() => setEditing(false)} />
      )}
    </>
  );
}

const CONSENT_TONE = {
  unknown: undefined,
  requested: "warning",
  granted: "brand",
  declined: "danger",
  withdrawn: "danger",
} as const;

/** WhatsApp marketing consent: recorded by the shop, or asked with the opt-in message approved by Meta. */
function WhatsAppConsentRow({ customer: c }: { customer: Customer }) {
  const { t } = useTranslation();
  const shop = useShop();
  const toast = useToast();
  const record = useSetWhatsAppConsent(c.id);
  const ask = useRequestWhatsAppConsent(c.id);
  const state = c.whatsapp_consent;
  const canWrite = shop.can("sales.customers.write");
  const askable = state === "unknown" || state === "requested";
  return (
    <div>
      <dt className="mb-1 text-muted">{t("customers.consent.title")}</dt>
      <dd className="flex flex-col gap-2">
        <span>
          <Badge tone={CONSENT_TONE[state]}>
            {t(`customers.consent.${state}`)}
          </Badge>
          {c.whatsapp_consent_source && (
            <span className="ml-2 text-xs text-muted">
              {t(`customers.consent.via.${c.whatsapp_consent_source}`)}
              {c.whatsapp_consent_at
                ? ` · ${formatDate(c.whatsapp_consent_at, locale())}`
                : ""}
            </span>
          )}
        </span>
        {canWrite && (
          <span className="flex flex-wrap gap-2">
            {state !== "granted" &&
              state !== "declined" &&
              state !== "withdrawn" && (
                <Button
                  size="sm"
                  variant="secondary"
                  loading={record.isPending}
                  onClick={() => record.mutate(true)}
                >
                  {t("customers.consent.record")}
                </Button>
              )}
            {askable && (
              <Button
                size="sm"
                variant="secondary"
                loading={ask.isPending}
                onClick={() =>
                  ask.mutate(undefined, {
                    onSuccess: () => toast(t("customers.consent.asked")),
                  })
                }
              >
                {t("customers.consent.ask")}
              </Button>
            )}
            {state === "granted" && (
              <Button
                size="sm"
                variant="ghost"
                loading={record.isPending}
                onClick={() => record.mutate(false)}
              >
                {t("customers.consent.stop")}
              </Button>
            )}
          </span>
        )}
        <ErrorBanner error={record.error ?? ask.error} />
        {state === "unknown" && (
          <span className="text-xs text-muted">
            {t("customers.consent.hint")}
          </span>
        )}
      </dd>
    </div>
  );
}

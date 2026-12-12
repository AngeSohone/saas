import type { Provider, ProviderInput } from "@gnango/api-client";
import { Link, useNavigate } from "@tanstack/react-router";
import { Plus, Search } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Pagination, usePaged } from "@/components/pagination";
import { Badge, Button, Dialog, EmptyState, ErrorBanner, Field, Input, PageHeader, Spinner, Table, Td, Textarea, Th } from "@/components/ui";
import { fieldError } from "@/lib/errors";
import { useSaveProvider, useProviders } from "@/lib/queries";
import { useDebounced } from "@/lib/use-debounced";
import { useShop } from "@/shop";

export function ProvidersPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const query = useDebounced(q.trim(), 250);
  const providers = useProviders(query);
  const paged = usePaged(providers.data?.items, query);
  const [creating, setCreating] = useState(false);

  return (
    <>
      <PageHeader
        title={t("providers.title")}
        actions={
          shop.can("catalog.providers.write") && (
            <Button onClick={() => setCreating(true)}>
              <Plus className="size-4" aria-hidden />
              {t("providers.new")}
            </Button>
          )
        }
      />
      <div className="relative mb-4 max-w-md">
        <Search className="pointer-events-none absolute top-3 left-3 size-5 text-muted" aria-hidden />
        <Input type="search" className="pl-10" aria-label={t("common.search")} placeholder={t("providers.searchPlaceholder")} value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <ErrorBanner error={providers.error} onRetry={() => void providers.refetch()} />
      {providers.isLoading ? (
        <Spinner />
      ) : !providers.data?.items.length ? (
        <EmptyState>{q ? t("common.noResults") : t("providers.empty")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("common.name")}</Th>
              <Th className="hidden md:table-cell">{t("providers.contact")}</Th>
              <Th>{t("providers.phone")}</Th>
              <Th className="hidden lg:table-cell">{t("providers.leadTime")}</Th>
              <Th>{t("common.status")}</Th>
            </tr>
          </thead>
          <tbody>
            {paged.items.map((p) => (
              <tr key={p.id} className="hover:bg-canvas">
                <Td>
                  <Link to="/providers/$providerId" params={{ providerId: p.id }} className="font-medium text-brand-dark hover:underline">
                    {p.name}
                  </Link>
                </Td>
                <Td className="hidden md:table-cell">{p.contact_name ?? "—"}</Td>
                <Td>{p.phone ? <a href={`tel:${p.phone}`} className="hover:underline">{p.phone}</a> : "—"}</Td>
                <Td className="hidden lg:table-cell">{p.lead_time_days}</Td>
                <Td>
                  <Badge tone={p.active ? "brand" : "neutral"}>{p.active ? t("common.active") : t("common.inactive")}</Badge>
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination {...paged.pagination} />
      {creating && (
        <Dialog open onClose={() => setCreating(false)} title={t("providers.new")}>
          <ProviderForm
            onCancel={() => setCreating(false)}
            onSaved={(p) => {
              setCreating(false);
              void navigate({ to: "/providers/$providerId", params: { providerId: p.id } });
            }}
          />
        </Dialog>
      )}
    </>
  );
}

const EMPTY: ProviderInput = { name: "", contact_name: "", phone: "", email: "", address: "", payment_terms: "", lead_time_days: 7, notes: "" };

/** Create (no `provider`) or edit form. */
export function ProviderForm({ provider, onSaved, onCancel }: { provider?: Provider; onSaved: (p: Provider) => void; onCancel?: () => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const save = useSaveProvider(provider);
  const [form, setForm] = useState<ProviderInput>(() => (provider ? { ...EMPTY, ...provider } : EMPTY));
  const set = (patch: Partial<ProviderInput>) => setForm((f) => ({ ...f, ...patch }));
  const err = (name: string) => fieldError(save.error, name);
  const text = (key: "contact_name" | "phone" | "email" | "address" | "payment_terms" | "notes") => ({
    value: form[key] ?? "",
    onChange: (e: { target: { value: string } }) => set({ [key]: e.target.value }),
  });

  async function submit(e: FormEvent) {
    e.preventDefault();
    const blank = (v: string | null | undefined) => (v?.trim() ? v.trim() : null);
    const saved = await save.mutateAsync({
      name: form.name.trim(),
      contact_name: blank(form.contact_name),
      phone: blank(form.phone),
      email: blank(form.email),
      address: blank(form.address),
      payment_terms: blank(form.payment_terms),
      lead_time_days: form.lead_time_days,
      notes: blank(form.notes),
    });
    toast(t("providers.saved"));
    onSaved(saved);
  }

  return (
    <form className="flex flex-col gap-4" onSubmit={(e) => void submit(e).catch(() => undefined)}>
      <ErrorBanner error={save.error} />
      <Field label={t("common.name")} error={err("name")}>
        {(p) => <Input {...p} required maxLength={120} value={form.name} onChange={(e) => set({ name: e.target.value })} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("providers.contact")} optional error={err("contact_name")}>{(p) => <Input {...p} maxLength={120} {...text("contact_name")} />}</Field>
        <Field label={t("providers.phone")} optional error={err("phone")}>{(p) => <Input {...p} type="tel" maxLength={32} {...text("phone")} />}</Field>
        <Field label={t("providers.email")} optional error={err("email")}>{(p) => <Input {...p} type="email" maxLength={254} {...text("email")} />}</Field>
        <Field label={t("providers.leadTime")} error={err("lead_time_days")}>
          {(p) => <Input {...p} type="number" min={0} max={365} value={form.lead_time_days} onChange={(e) => set({ lead_time_days: Number(e.target.value) })} />}
        </Field>
      </div>
      <Field label={t("providers.address")} optional error={err("address")}>{(p) => <Input {...p} maxLength={300} {...text("address")} />}</Field>
      <Field label={t("providers.paymentTerms")} optional error={err("payment_terms")}>{(p) => <Input {...p} maxLength={120} {...text("payment_terms")} />}</Field>
      <Field label={t("providers.notes")} optional error={err("notes")}>{(p) => <Textarea {...p} maxLength={1000} {...text("notes")} />}</Field>
      <div className="flex justify-end gap-2">
        {onCancel && (
          <Button type="button" variant="secondary" onClick={onCancel}>
            {t("common.cancel")}
          </Button>
        )}
        <Button type="submit" loading={save.isPending} disabled={!form.name.trim()}>
          {provider ? t("common.save") : t("common.create")}
        </Button>
      </div>
    </form>
  );
}

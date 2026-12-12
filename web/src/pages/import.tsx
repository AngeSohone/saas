import type { ImportPlan } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { Download, FileUp } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  CardTitle,
  ErrorBanner,
  PageHeader,
  Select,
  Table,
  Td,
  Th,
} from "@/components/ui";
import { useImportCatalog } from "@/lib/queries";

type Mapping = Record<string, Record<string, string>>;
const SHOWN_ROWS = 100;
const TONES = {
  create: "brand",
  update: "warning",
  skip: "neutral",
  error: "danger",
} as const;

/**
 * Import categories, providers and products from a CSV or Excel file: pick the file, read the plan
 * (every row create / update / skip / error, nothing written), fix the column mapping if needed, then import.
 */
export function ImportPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const run = useImportCatalog();
  const [file, setFile] = useState<File | null>(null);
  const [mapping, setMapping] = useState<Mapping | undefined>();
  const plan = run.data;

  function preview(next: File, withMapping?: Mapping) {
    run.mutate({ file: next, apply: false, mapping: withMapping });
  }

  function pick(next: File | undefined) {
    if (!next) return;
    setFile(next);
    setMapping(undefined);
    preview(next);
  }

  function remap(kind: string, header: string, field: string) {
    if (!plan || !file) return;
    const next: Mapping = JSON.parse(JSON.stringify(plan.mappings));
    const current = { ...(next[kind] ?? {}) };
    delete current[header];
    for (const [h, f] of Object.entries(current))
      if (field && f === field) delete current[h]; // one column per field
    if (field) current[header] = field;
    next[kind] = current;
    setMapping(next);
    preview(file, next);
  }

  function apply() {
    if (!file) return;
    run.mutate(
      { file, apply: true, mapping },
      {
        onSuccess: (done) => {
          if (done.applied) toast(t("import.done"), "success");
        },
      },
    );
  }

  return (
    <>
      <PageHeader
        title={t("import.title")}
        subtitle={t("import.subtitle")}
        actions={
          <a href="/gnango-modele-import.xlsx" download>
            <Button variant="secondary">
              <Download className="size-4" aria-hidden />
              {t("import.template")}
            </Button>
          </a>
        }
      />
      <Card className="mb-5">
        <input
          ref={input}
          type="file"
          accept=".csv,.txt,.xlsx"
          className="sr-only"
          aria-label={t("import.choose")}
          onChange={(e) => {
            pick(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="secondary"
            loading={run.isPending}
            onClick={() => input.current?.click()}
          >
            <FileUp className="size-4" aria-hidden />
            {t("import.choose")}
          </Button>
          <span className="text-sm text-muted">
            {file ? file.name : t("import.formats")}
          </span>
        </div>
      </Card>
      <ErrorBanner error={run.error} />
      {plan && <Plan plan={plan} onRemap={remap} />}
      {plan && !plan.applied && (
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <Button disabled={!plan.ok} loading={run.isPending} onClick={apply}>
            {t("import.apply")}
          </Button>
          {plan.errors > 0 && (
            <span className="text-sm text-danger">
              {t("import.blocked", { count: plan.errors })}
            </span>
          )}
        </div>
      )}
      {plan?.applied && (
        <Link to="/products" className="mt-5 inline-block">
          <Button variant="secondary">{t("import.seeProducts")}</Button>
        </Link>
      )}
    </>
  );
}

function Plan({
  plan,
  onRemap,
}: {
  plan: ImportPlan;
  onRemap: (kind: string, header: string, field: string) => void;
}) {
  const { t } = useTranslation();
  const rows = [...plan.rows].sort(
    (a, b) => Number(b.action === "error") - Number(a.action === "error"),
  );
  return (
    <div className="flex flex-col gap-5">
      <Card>
        <CardTitle>
          {plan.applied ? t("import.result") : t("import.preview")}
        </CardTitle>
        <ul className="flex flex-col gap-2 text-sm">
          {Object.entries(plan.counts).map(([kind, actions]) => (
            <li key={kind} className="flex flex-wrap items-center gap-2">
              <span className="w-28 font-medium">
                {t(`import.kind.${kind}`)}
              </span>
              {Object.entries(actions).map(([action, n]) => (
                <Badge
                  key={action}
                  tone={TONES[action as keyof typeof TONES] ?? "neutral"}
                >
                  {t(`import.action.${action}`, { count: n })}
                </Badge>
              ))}
            </li>
          ))}
        </ul>
        {plan.opening_stock > 0 && (
          <p className="mt-3 text-sm text-muted">
            {t("import.opening", { count: plan.opening_stock })}
          </p>
        )}
      </Card>

      {!plan.applied && (
        <Card>
          <CardTitle>{t("import.columns")}</CardTitle>
          <p className="mb-3 text-sm text-muted">{t("import.columnsHint")}</p>
          {Object.keys(plan.mappings).map((kind) => {
            const mapped = plan.mappings[kind] ?? {};
            const headers = [
              ...Object.keys(mapped),
              ...(plan.unmapped[kind] ?? []),
            ];
            return (
              <div key={kind} className="mb-4 last:mb-0">
                <h3 className="mb-2 text-sm font-medium">
                  {t(`import.kind.${kind}`)}
                </h3>
                <div className="grid gap-2 md:grid-cols-2 lg:grid-cols-3">
                  {headers.map((header) => (
                    <label
                      key={header}
                      className="flex items-center gap-2 text-sm"
                    >
                      <span className="w-40 shrink-0 truncate" title={header}>
                        {header}
                      </span>
                      <Select
                        value={mapped[header] ?? ""}
                        onChange={(e) => onRemap(kind, header, e.target.value)}
                      >
                        <option value="">{t("import.ignore")}</option>
                        {(plan.fields[kind] ?? []).map((f) => (
                          <option key={f} value={f}>
                            {f}
                          </option>
                        ))}
                      </Select>
                    </label>
                  ))}
                </div>
              </div>
            );
          })}
        </Card>
      )}

      <Table>
        <thead>
          <tr>
            <Th>{t("import.line")}</Th>
            <Th>{t("import.what")}</Th>
            <Th>{t("import.name")}</Th>
            <Th>{t("import.status")}</Th>
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, SHOWN_ROWS).map((r, i) => (
            <tr key={`${r.kind}-${r.line}-${i}`}>
              <Td>{r.line}</Td>
              <Td>{t(`import.kind.${r.kind}`)}</Td>
              <Td>{r.name}</Td>
              <Td>
                <Badge
                  tone={TONES[r.action as keyof typeof TONES] ?? "neutral"}
                >
                  {t(`import.action.${r.action}`, { count: 1 })}
                </Badge>
                {r.message && (
                  <span className="ml-2 text-muted">{r.message}</span>
                )}
              </Td>
            </tr>
          ))}
        </tbody>
      </Table>
      {rows.length > SHOWN_ROWS && (
        <p className="text-sm text-muted">
          {t("import.more", { count: rows.length - SHOWN_ROWS })}
        </p>
      )}
    </div>
  );
}

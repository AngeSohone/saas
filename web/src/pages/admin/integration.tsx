import { isApiError, type Integration, type IntegrationPatch } from "@gnango/api-client";
import { Link } from "@tanstack/react-router";
import { ArrowLeft, KeyRound, ShieldCheck } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Badge, Button, Card, CardTitle, ErrorBanner, Field, Input, PageHeader, Select, Spinner } from "@/components/ui";
import { useConfigureIntegration, useIntegration } from "@/lib/queries";

import { statusOf } from "./integrations";

export function IntegrationPage({ provider }: { provider: string }) {
  const integration = useIntegration(provider);
  if (integration.isLoading) return <Spinner />;
  if (!integration.data) return <ErrorBanner error={integration.error} onRetry={() => void integration.refetch()} />;
  // remount after each save: secret inputs empty again, public values from the server
  return <IntegrationForm key={integration.data.version} integration={integration.data} />;
}

function IntegrationForm({ integration }: { integration: Integration }) {
  const { t } = useTranslation();
  const toast = useToast();
  const save = useConfigureIntegration(integration);
  const initial = Object.fromEntries(integration.fields.filter((f) => !f.secret).map((f) => [f.name, f.value ?? ""]));
  const [values, setValues] = useState<Record<string, string>>(initial);
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const [cleared, setCleared] = useState<Set<string>>(new Set());
  const [environment, setEnvironment] = useState(integration.environment);
  const [enabled, setEnabled] = useState(integration.enabled);
  const status = statusOf(integration);
  const failedField =
    isApiError(save.error) && typeof save.error.problem.details === "object"
      ? (save.error.problem.details as { field?: string } | null)?.field
      : undefined;

  function body(): IntegrationPatch {
    const settings: Record<string, string | null> = {};
    const secretBody: Record<string, string | null> = {};
    for (const f of integration.fields) {
      if (cleared.has(f.name)) (f.secret ? secretBody : settings)[f.name] = null;
      else if (f.secret && secrets[f.name]?.trim()) secretBody[f.name] = secrets[f.name]!.trim();
      else if (!f.secret && (values[f.name] ?? "") !== (initial[f.name] ?? "") && values[f.name]?.trim())
        settings[f.name] = values[f.name]!.trim();
    }
    return {
      settings,
      secrets: secretBody,
      ...(environment !== integration.environment ? { environment } : {}),
      ...(enabled !== integration.enabled ? { enabled } : {}),
    };
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    await save.mutateAsync(body());
    toast(t("admin.integrations.saved"));
  }

  return (
    <form onSubmit={(e) => void submit(e).catch(() => window.scrollTo({ top: 0 }))}>
      <Link to="/admin/integrations" className="mb-4 inline-flex items-center gap-1 text-sm text-muted hover:text-brand-text">
        <ArrowLeft className="size-4" aria-hidden />
        {t("admin.integrations.title")}
      </Link>
      <PageHeader
        title={t(`admin.providers.${integration.provider}.name`)}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={status.tone}>{t(`admin.integrations.status.${status.key}`)}</Badge>
            <span>{t(`admin.providers.${integration.provider}.description`)}</span>
          </span>
        }
        actions={
          <Button type="submit" loading={save.isPending}>
            {t("common.save")}
          </Button>
        }
      />
      <ErrorBanner error={save.error} />
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <Card>
          <CardTitle>{t("admin.integrations.credentials")}</CardTitle>
          <div className="flex flex-col gap-4">
            {integration.fields.map((f) => {
              const label = t(`admin.fields.${f.name}`, { defaultValue: f.name });
              const error = failedField === f.name ? t("admin.integrations.invalidField") : undefined;
              const isCleared = cleared.has(f.name);
              const clear = !f.required && f.is_set && (
                <button
                  type="button"
                  className="text-sm text-danger hover:underline"
                  onClick={() => setCleared((c) => new Set(c).add(f.name))}
                >
                  {t("admin.integrations.clear")}
                </button>
              );
              return f.secret ? (
                <Field
                  key={f.name}
                  label={label}
                  optional={!f.required}
                  error={error}
                  hint={
                    isCleared
                      ? t("admin.integrations.willClear")
                      : f.is_set
                        ? t("admin.integrations.secretKept", { hint: f.hint })
                        : t("admin.integrations.secretHint")
                  }
                >
                  {(p) => (
                    <div className="flex items-center gap-2">
                      <KeyRound className="size-4 shrink-0 text-muted" aria-hidden />
                      <Input
                        {...p}
                        type="password"
                        autoComplete="new-password"
                        spellCheck={false}
                        disabled={isCleared}
                        placeholder={f.is_set ? f.hint ?? "••••" : ""}
                        value={secrets[f.name] ?? ""}
                        onChange={(e) => setSecrets((s) => ({ ...s, [f.name]: e.target.value }))}
                      />
                      {clear}
                    </div>
                  )}
                </Field>
              ) : (
                <Field
                  key={f.name}
                  label={label}
                  optional={!f.required}
                  error={error}
                  hint={isCleared ? t("admin.integrations.willClear") : t(`admin.hints.${f.name}`, { defaultValue: "" }) || undefined}
                >
                  {(p) => (
                    <div className="flex items-center gap-2">
                      <Input
                        {...p}
                        spellCheck={false}
                        disabled={isCleared}
                        value={values[f.name] ?? ""}
                        onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))}
                      />
                      {clear}
                    </div>
                  )}
                </Field>
              );
            })}
          </div>
        </Card>
        <div className="flex flex-col gap-6">
          <Card>
            <CardTitle>{t("admin.integrations.activation")}</CardTitle>
            <div className="flex flex-col gap-4">
              <Field label={t("admin.integrations.environment")}>
                {(p) => (
                  <Select {...p} value={environment} onChange={(e) => setEnvironment(e.target.value as typeof environment)}>
                    <option value="sandbox">{t("admin.integrations.environments.sandbox")}</option>
                    <option value="production">{t("admin.integrations.environments.production")}</option>
                  </Select>
                )}
              </Field>
              <label className="flex items-center gap-3">
                <input
                  type="checkbox"
                  className="size-5 accent-brand"
                  checked={enabled}
                  onChange={(e) => setEnabled(e.target.checked)}
                />
                <span className="font-medium">{t("admin.integrations.enable")}</span>
              </label>
              {integration.missing.length > 0 && (
                <p className="text-sm text-muted">
                  {t("admin.integrations.missing")}{" "}
                  {integration.missing.map((m) => t(`admin.fields.${m}`, { defaultValue: m })).join(", ")}
                </p>
              )}
            </div>
          </Card>
          <Card>
            <p className="flex gap-2 text-sm text-muted">
              <ShieldCheck className="size-5 shrink-0 text-brand-text" aria-hidden />
              {t("admin.integrations.security")}
            </p>
          </Card>
        </div>
      </div>
    </form>
  );
}

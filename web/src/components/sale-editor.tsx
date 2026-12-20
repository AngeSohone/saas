import { useTranslation } from "react-i18next";

import { Field, Input, Select } from "@/components/ui";

export interface SaleDraft {
  percent: string;
  preset: string; // "winter" | "summer" | "black" | "custom"
  custom: string;
  starts: string; // yyyy-mm-dd
  ends: string;
}

export const emptySale = (): SaleDraft => ({
  percent: "",
  preset: "winter",
  custom: "",
  starts: "",
  ends: "",
});

const PRESETS = ["winter", "summer", "black"] as const;

const presetName = (t: (k: string) => string, draft: SaleDraft) =>
  draft.preset === "custom"
    ? draft.custom.trim()
    : t(`sale.preset${draft.preset[0]!.toUpperCase()}${draft.preset.slice(1)}`);

/** What the API takes, or null when no percentage is given (no sale). Dates cover whole days. */
export function saleBody(draft: SaleDraft, t: (k: string) => string) {
  const percent = Number(draft.percent);
  if (!draft.percent.trim() || !Number.isFinite(percent)) return null;
  return {
    percent: Math.round(percent),
    label: presetName(t, draft) || null,
    starts_at: draft.starts ? `${draft.starts}T00:00:00Z` : null,
    ends_at: draft.ends ? `${draft.ends}T23:59:59Z` : null,
  };
}

export function saleDraftOf(
  d?: { percent: number; label?: string | null; starts_at?: string | null; ends_at?: string | null } | null,
): SaleDraft {
  if (!d) return emptySale();
  const known: Record<string, string> = {
    "Soldes d'hiver": "winter",
    "Winter sale": "winter",
    "Soldes d'été": "summer",
    "Summer sale": "summer",
    "Black Friday": "black",
  };
  const preset = d.label ? (known[d.label] ?? "custom") : "winter";
  return {
    percent: String(d.percent),
    preset,
    custom: preset === "custom" ? (d.label ?? "") : "",
    starts: d.starts_at?.slice(0, 10) ?? "",
    ends: d.ends_at?.slice(0, 10) ?? "",
  };
}

/** The fields of a sale: percentage, a name customers see, and optional dates. */
export function SaleFields({
  draft,
  onChange,
}: {
  draft: SaleDraft;
  onChange: (d: SaleDraft) => void;
}) {
  const { t } = useTranslation();
  const set = (patch: Partial<SaleDraft>) => onChange({ ...draft, ...patch });
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Field label={t("sale.percent")}>
        {(p) => (
          <Input
            {...p}
            type="number"
            min={1}
            max={90}
            step={1}
            inputMode="numeric"
            value={draft.percent}
            onChange={(e) => set({ percent: e.target.value })}
          />
        )}
      </Field>
      <Field label={t("sale.name")}>
        {(p) => (
          <Select
            {...p}
            value={draft.preset}
            onChange={(e) => set({ preset: e.target.value })}
          >
            {PRESETS.map((k) => (
              <option key={k} value={k}>
                {t(`sale.preset${k[0]!.toUpperCase()}${k.slice(1)}`)}
              </option>
            ))}
            <option value="custom">{t("sale.custom")}</option>
          </Select>
        )}
      </Field>
      {draft.preset === "custom" && (
        <Field label={t("sale.custom")} className="md:col-span-2">
          {(p) => (
            <Input
              {...p}
              maxLength={40}
              value={draft.custom}
              onChange={(e) => set({ custom: e.target.value })}
            />
          )}
        </Field>
      )}
      <Field label={t("sale.starts")}>
        {(p) => (
          <Input
            {...p}
            type="date"
            value={draft.starts}
            onChange={(e) => set({ starts: e.target.value })}
          />
        )}
      </Field>
      <Field label={t("sale.ends")} hint={t("sale.endsHint")}>
        {(p) => (
          <Input
            {...p}
            type="date"
            value={draft.ends}
            onChange={(e) => set({ ends: e.target.value })}
          />
        )}
      </Field>
    </div>
  );
}

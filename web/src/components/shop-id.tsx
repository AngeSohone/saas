import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

/** An identifier in monospace with a copy button. */
export function CopyId({ id }: { id: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  return (
    <span className="inline-flex items-center gap-1.5">
      <code className="rounded bg-canvas px-1.5 py-0.5 font-mono text-xs text-ink select-all">
        {id}
      </code>
      <button
        type="button"
        aria-label={t("shopId.copy")}
        title={copied ? t("shopId.copied") : t("shopId.copy")}
        onClick={() =>
          void navigator.clipboard.writeText(id).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          })
        }
        className="rounded p-1 text-muted hover:bg-brand-soft hover:text-brand-text"
      >
        {copied ? (
          <Check className="size-3.5" aria-hidden />
        ) : (
          <Copy className="size-3.5" aria-hidden />
        )}
      </button>
    </span>
  );
}

/** The shop's identifier (what support and the public links ask for), one tap to copy. */
export function ShopId({ id }: { id: string }) {
  const { t } = useTranslation();
  return (
    <p className="mb-4 flex flex-wrap items-center gap-2 text-sm text-muted">
      <span>{t("shopId.label")}</span>
      <CopyId id={id} />
    </p>
  );
}

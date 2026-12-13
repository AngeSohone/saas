import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import { createContext, type ReactNode, useCallback, useContext, useState } from "react";
import { useTranslation } from "react-i18next";

import { errorMessage } from "@/lib/errors";
import { cn } from "@/lib/utils";

type Tone = "success" | "error" | "info";

interface Toast {
  id: number;
  title: string;
  message?: string;
  tone: Tone;
}

type Push = (title: string, tone?: Tone, message?: string) => void;

const ToastContext = createContext<Push>(() => {});

const STYLE: Record<Tone, { icon: typeof Info; accent: string; iconColor: string }> = {
  success: { icon: CheckCircle2, accent: "before:bg-brand", iconColor: "text-brand-text" },
  error: { icon: AlertCircle, accent: "before:bg-danger", iconColor: "text-danger" },
  info: { icon: Info, accent: "before:bg-accent", iconColor: "text-accent" },
};

/** Light notifications at the bottom right: icon, title, optional sentence; they leave on their own. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const [toasts, setToasts] = useState<Toast[]>([]);
  const close = useCallback((id: number) => setToasts((all) => all.filter((x) => x.id !== id)), []);
  const push = useCallback<Push>(
    (title, tone = "success", message) => {
      const id = Date.now() + Math.random();
      setToasts((all) => [...all.slice(-2), { id, title, message, tone }]);
      setTimeout(() => close(id), tone === "error" ? 7000 : 4000);
    },
    [close],
  );
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div aria-live="polite" className="no-print pointer-events-none fixed bottom-4 right-4 z-50 flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2">
        {toasts.map((toast) => {
          const { icon: Icon, accent, iconColor } = STYLE[toast.tone];
          return (
            <div
              key={toast.id}
              role={toast.tone === "error" ? "alert" : "status"}
              className={cn(
                "gn-toast pointer-events-auto relative flex items-start gap-3 overflow-hidden rounded-lg border border-line bg-surface py-3 pl-5 pr-3 text-ink shadow-lg",
                "before:absolute before:inset-y-0 before:left-0 before:w-1",
                accent,
              )}
            >
              <Icon className={cn("mt-0.5 size-5 shrink-0", iconColor)} aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold">{toast.title}</p>
                {toast.message && <p className="mt-0.5 text-sm text-muted">{toast.message}</p>}
              </div>
              <button
                type="button"
                onClick={() => close(toast.id)}
                aria-label={t("common.close")}
                className="rounded p-1 text-muted hover:bg-canvas hover:text-ink"
              >
                <X className="size-4" aria-hidden />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}

/** Show an error as a toast, in the same words as the error banners. */
export function useErrorToast() {
  const push = useToast();
  const { t } = useTranslation();
  return useCallback((error: unknown) => {
    const { title, message } = errorMessage(error, t);
    push(title, "error", message);
  }, [push, t]);
}

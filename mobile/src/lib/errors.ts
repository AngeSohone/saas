import { ApiError } from "@gnango/api-client";
import type { TFunction } from "i18next";

export type ErrorKind = "suspended" | "forbidden" | "network" | "conflict" | "notFound" | "limit" | "rejected" | "generic";

export function errorKind(error: unknown): ErrorKind {
  if (error instanceof ApiError) {
    if (error.status === 412 || error.code === "VERSION_CONFLICT") return "conflict";
    if (error.code === "SHOP_SUSPENDED") return "suspended";
    if (error.status === 401 || error.status === 403) return "forbidden";
    if (error.status === 404) return "notFound";
    if (error.code === "PLAN_LIMIT_REACHED") return "limit";
    if (error.status >= 400 && error.status < 500) return "rejected";
    return "generic";
  }
  if (error instanceof TypeError) return "network";
  return "generic";
}

/** Short title + one helpful sentence; technical ids (trace) are never shown. */
export function friendlyError(error: unknown, t: TFunction): { kind: ErrorKind; title: string; message: string } {
  const kind = errorKind(error);
  const detail = error instanceof ApiError && kind === "rejected" ? error.problem.detail : undefined;
  return { kind, title: t(`errors.${kind}.title`), message: detail || t(`errors.${kind}.body`) };
}

/** One line, for small spaces (scanner overlay). */
export function errorMessage(error: unknown, t: TFunction): string {
  const { title, message } = friendlyError(error, t);
  return `${title}. ${message}`;
}

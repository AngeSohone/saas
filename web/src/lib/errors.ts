import { ApiError } from "@gnango/api-client";
import type { TFunction } from "i18next";

export type ErrorKind = "suspended" | "forbidden" | "network" | "conflict" | "notFound" | "validation" | "limit" | "rejected" | "generic";

/** A short title and one sentence the user can act on. The trace id is never shown, only logged. */
export interface FriendlyError {
  kind: ErrorKind;
  title: string;
  message: string;
}

export function errorKind(error: unknown): ErrorKind {
  if (error instanceof ApiError) {
    if (error.status === 412 || error.code === "VERSION_CONFLICT") return "conflict";
    if (error.code === "SHOP_SUSPENDED") return "suspended";
    if (error.status === 401 || error.status === 403) return "forbidden";
    if (error.status === 404) return "notFound";
    if (error.code === "VALIDATION_FAILED") return "validation";
    if (error.code === "PLAN_LIMIT_REACHED") return "limit";
    if (error.status >= 400 && error.status < 500) return "rejected";
    return "generic";
  }
  if (error instanceof TypeError) return "network";
  return "generic";
}

export function errorMessage(error: unknown, t: TFunction): FriendlyError {
  const kind = errorKind(error);
  if (error instanceof ApiError && error.problem.trace_id) {
    console.info(`[gnango] ${error.status} ${error.code ?? ""} trace=${error.problem.trace_id}`); // for support
  }
  // business rules refused by the server explain themselves (e.g. "SPI is only for UEMOA shops")
  // known rule codes have a translated sentence; others fall back to the server's (English) detail
  const coded =
    error instanceof ApiError && error.code ? t(`errors.codes.${error.code}`, { defaultValue: "" }) : "";
  const detail = error instanceof ApiError && kind === "rejected" ? error.problem.detail : undefined;
  return { kind, title: t(`errors.${kind}.title`), message: coded || detail || t(`errors.${kind}.body`) };
}

/** The server's message for one form field, if the last request failed validation on it. */
export function fieldError(error: unknown, field: string): string | undefined {
  return error instanceof ApiError ? error.fieldErrors()[field] : undefined;
}

/** RFC 9457 problem details as returned by every Gnango service. */
export interface FieldError {
  field: string;
  message: string;
  type: string;
}

export interface Problem {
  type?: string;
  title: string;
  status: number;
  detail?: string | null;
  code?: string;
  trace_id?: string;
  errors?: FieldError[];
  [extra: string]: unknown;
}

export class ApiError extends Error {
  readonly status: number;
  readonly problem: Problem;

  constructor(status: number, problem: Problem) {
    super(problem.detail || problem.title || `HTTP ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.problem = problem;
  }

  get code(): string {
    return this.problem.code ?? `HTTP_${this.status}`;
  }

  /** Field errors keyed by the last segment of the location ("body.variants.0.sku" -> "variants.0.sku"). */
  fieldErrors(): Record<string, string> {
    const out: Record<string, string> = {};
    for (const e of this.problem.errors ?? []) out[e.field.replace(/^(body|query|path)\./, "")] = e.message;
    return out;
  }

  static from(status: number, body: unknown): ApiError {
    if (body && typeof body === "object" && "title" in body) return new ApiError(status, body as Problem);
    return new ApiError(status, { title: typeof body === "string" && body ? body : `HTTP ${status}`, status });
  }
}

export function isApiError(error: unknown, code?: string): error is ApiError {
  return error instanceof ApiError && (code === undefined || error.code === code);
}

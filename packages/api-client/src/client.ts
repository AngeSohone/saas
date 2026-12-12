import createClient, { type Client, type Middleware } from "openapi-fetch";

import type { paths as AccountPaths } from "./generated/account";
import type { paths as CatalogPaths } from "./generated/catalog";
import type { paths as InventoryPaths } from "./generated/inventory";
import type { paths as MarketingPaths } from "./generated/marketing";
import type { paths as SalesPaths } from "./generated/sales";
import { newTraceparent, newUuid } from "./ids";
import { ApiError } from "./problem";

export interface ShopContext {
  id: string;
  role: "owner" | "vendor" | "admin";
}

export interface ApiOptions {
  /** Gateway origin, e.g. "https://api.gnango.app"; "" for same-origin (web dev server proxy). */
  baseUrl: string;
  getAccessToken: () => Promise<string | null> | string | null;
  getShop: () => ShopContext | null;
  /**
   * Local development without the APISIX gateway: send the shop headers the gateway would set.
   * In any deployed environment the gateway strips them and resolves the role itself.
   */
  sendGatewayHeaders?: boolean;
  language?: () => string;
  onUnauthorized?: () => void;
  fetch?: typeof fetch;
}

export interface GnangoApi {
  account: Client<AccountPaths>;
  catalog: Client<CatalogPaths>;
  inventory: Client<InventoryPaths>;
  marketing: Client<MarketingPaths>;
  sales: Client<SalesPaths>;
}

export function createApi(options: ApiOptions): GnangoApi {
  const middleware: Middleware = {
    async onRequest({ request }) {
      const token = await options.getAccessToken();
      if (token) request.headers.set("Authorization", `Bearer ${token}`);
      const shop = options.getShop();
      if (shop) {
        request.headers.set("X-Shop-Id", shop.id);
        if (options.sendGatewayHeaders) {
          request.headers.set("X-Gnango-Shop-Id", shop.id);
          request.headers.set("X-Gnango-Role", shop.role);
        }
      }
      request.headers.set("Accept-Language", options.language?.() ?? "fr");
      if (!request.headers.has("traceparent")) request.headers.set("traceparent", newTraceparent());
      return request;
    },
    async onResponse({ response }) {
      if (response.status === 401) options.onUnauthorized?.();
      return response;
    },
  };
  const make = <Paths extends {}>(): Client<Paths> => {
    const client = createClient<Paths>({ baseUrl: options.baseUrl, fetch: options.fetch });
    client.use(middleware);
    return client;
  };
  return {
    account: make<AccountPaths>(),
    catalog: make<CatalogPaths>(),
    inventory: make<InventoryPaths>(),
    marketing: make<MarketingPaths>(),
    sales: make<SalesPaths>(),
  };
}

interface FetchResult<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

/** Await an openapi-fetch call and return its data, or throw an ApiError built from problem+json. */
export async function unwrap<T>(call: Promise<FetchResult<T>>): Promise<T> {
  const { data, error, response } = await call;
  if (!response.ok) throw ApiError.from(response.status, error);
  return data as T;
}

/** Optimistic concurrency: resources carry `version`; updates send it back as a strong ETag. */
export function ifMatch(version: number): { "If-Match": string } {
  return { "If-Match": `"${version}"` };
}

/** Operations that change stock or money require one; reuse the same key when retrying the same action. */
export function idempotencyKey(): { "Idempotency-Key": string } {
  return { "Idempotency-Key": newUuid() };
}

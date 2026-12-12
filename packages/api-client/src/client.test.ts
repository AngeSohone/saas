import { describe, expect, it, vi } from "vitest";

import { createApi, ifMatch, unwrap } from "./client";
import { ApiError } from "./problem";

function api(fetchImpl: typeof fetch, sendGatewayHeaders = true, onUnauthorized = vi.fn()) {
  return createApi({
    baseUrl: "http://gateway.test",
    getAccessToken: async () => "tok",
    getShop: () => ({ id: "shop-1", role: "owner" }),
    sendGatewayHeaders,
    language: () => "en",
    onUnauthorized,
    fetch: fetchImpl,
  });
}

describe("createApi", () => {
  it("sends auth, shop, language and trace headers", async () => {
    let seen: Request | undefined;
    const fetchImpl = vi.fn(async (req: Request) => {
      seen = req;
      return new Response(JSON.stringify({ items: [], next_cursor: null }), {
        headers: { "Content-Type": "application/json" },
      });
    }) as unknown as typeof fetch;
    const data = await unwrap(api(fetchImpl).catalog.GET("/api/v1/products", { params: { query: { q: "wax" } } }));
    expect(data.items).toEqual([]);
    expect(seen?.url).toBe("http://gateway.test/api/v1/products?q=wax");
    expect(seen?.headers.get("Authorization")).toBe("Bearer tok");
    expect(seen?.headers.get("X-Shop-Id")).toBe("shop-1");
    expect(seen?.headers.get("X-Gnango-Role")).toBe("owner");
    expect(seen?.headers.get("Accept-Language")).toBe("en");
    expect(seen?.headers.get("traceparent")).toMatch(/^00-/);
  });

  it("never sends gateway headers unless asked", async () => {
    let seen: Request | undefined;
    const fetchImpl = (async (req: Request) => {
      seen = req;
      return new Response("[]", { headers: { "Content-Type": "application/json" } });
    }) as unknown as typeof fetch;
    await api(fetchImpl, false).catalog.GET("/api/v1/categories");
    expect(seen?.headers.has("X-Gnango-Shop-Id")).toBe(false);
    expect(seen?.headers.get("X-Shop-Id")).toBe("shop-1");
  });

  it("turns problem+json into ApiError and reports 401", async () => {
    const onUnauthorized = vi.fn();
    const fetchImpl = (async () =>
      new Response(JSON.stringify({ title: "Unauthenticated", status: 401, code: "UNAUTHENTICATED" }), {
        status: 401,
        headers: { "Content-Type": "application/problem+json" },
      })) as unknown as typeof fetch;
    const call = unwrap(api(fetchImpl, true, onUnauthorized).account.GET("/api/v1/me"));
    await expect(call).rejects.toBeInstanceOf(ApiError);
    await expect(call).rejects.toMatchObject({ status: 401, code: "UNAUTHENTICATED" });
    expect(onUnauthorized).toHaveBeenCalled();
    expect(ifMatch(3)).toEqual({ "If-Match": '"3"' });
  });
});

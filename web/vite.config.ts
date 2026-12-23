import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

/**
 * Local stand-in for the APISIX gateway: one origin, /api/v1/* routed to the service that owns the path.
 * Keep in sync with the gateway routes (docs/architecture/api.md).
 */
const SERVICES: Record<string, string[]> = {
  // first: more specific than account's `shop` and `admin` prefixes (the first matching route wins)
  "http://localhost:8004": [
    "campaigns",
    "shop/channels",
    "shop/social-accounts",
    "shop/whatsapp-group",
    "social",
    "admin/shops/[^/]+/channels",
  ],
  // the same service under a distinct key: it must come before account's `admin` prefix
  "http://localhost:8005/": ["admin/customers"],
  "http://localhost:8001": [
    "me",
    "shops",
    "shop",
    "members",
    "invitations",
    "authz",
    "meta",
    "admin",
  ],
  "http://localhost:8002": ["products", "categories", "providers", "imports"],
  "http://localhost:8003": [
    "locations",
    "stock",
    "stock-counts",
    "supplies",
    "transfers",
    "reservations",
  ],
  "http://localhost:8005": [
    "customers",
    "orders",
    "payments",
    "sales",
    "whatsapp/news",
    "analytics",
    "expenses",
    "reviews",
    "public",
  ],
};

const proxy = {
  ...Object.fromEntries(
    Object.entries(SERVICES).flatMap(([target, prefixes]) =>
      prefixes.map((prefix) => [
        `^/api/v1/${prefix}(/|\\?|$)`,
        { target, changeOrigin: false },
      ]),
    ),
  ),
  // public product photos (dev store in catalog-service; production: S3/CDN)
  "^/media/": { target: "http://localhost:8002", changeOrigin: false },
};

/** Paths that carry no shop context (the gateway does not call forward-auth for them). */
const NO_SHOP = /^\/api\/v1\/(me|authz|meta|admin|invitations|shops)(\/|\?|$)/;

/**
 * Like APISIX forward-auth: before a shop request reaches a service, ask account-service /authz (with the
 * request's URI and method), refuse what it refuses (non-member, suspended or expired shop) and set the
 * X-Gnango-* headers from its answer, never from the client.
 */
function forwardAuth(): Plugin {
  return {
    name: "gnango-forward-auth",
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = req.url ?? "";
        if (!url.startsWith("/api/v1/") || NO_SHOP.test(url)) return next();
        delete req.headers["x-gnango-shop-id"];
        delete req.headers["x-gnango-role"];
        const shopId = req.headers["x-shop-id"];
        if (!shopId) return next(); // the service answers SHOP_CONTEXT_REQUIRED
        try {
          const answer = await fetch("http://localhost:8001/api/v1/authz", {
            headers: {
              authorization: String(req.headers.authorization ?? ""),
              "x-shop-id": String(shopId),
              "x-forwarded-uri": url,
              "x-forwarded-method": req.method ?? "GET",
              "accept-language": String(req.headers["accept-language"] ?? "fr"),
            },
          });
          if (!answer.ok) {
            res.statusCode = answer.status;
            res.setHeader(
              "content-type",
              answer.headers.get("content-type") ?? "application/problem+json",
            );
            res.end(await answer.text());
            return;
          }
          req.headers["x-gnango-shop-id"] =
            answer.headers.get("x-gnango-shop-id") ?? "";
          req.headers["x-gnango-role"] =
            answer.headers.get("x-gnango-role") ?? "";
          next();
        } catch {
          res.statusCode = 502;
          res.setHeader("content-type", "application/problem+json");
          res.end(
            JSON.stringify({
              title: "Bad Gateway",
              status: 502,
              code: "AUTHZ_UNREACHABLE",
            }),
          );
        }
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), forwardAuth()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: { port: 5173, strictPort: true, proxy },
  preview: { port: 5173, strictPort: true, proxy },
  test: {
    environment: "jsdom",
    globals: false,
    setupFiles: ["./src/test-setup.ts"],
  },
});

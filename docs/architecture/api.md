# API design

REST + JSON behind the APISIX gateway at `https://api.<domain>/api/v1/...`. Each service publishes its own OpenAPI 3.1 document. CI merges them into `contracts/openapi/gnango.yaml`, which generates the typed client used by web and mobile (`packages/api-client`).

Cross-cutting behaviour (auth, problem+json errors, versioning headers, ETags, tracing) is implemented once in the shared `gnango-web` library so every service behaves identically.

## Conventions

| Topic | Rule |
|---|---|
| Auth | `Authorization: Bearer <Keycloak access token>` + `X-Shop-Id: <uuid>` (active shop). Gateway resolves and injects `X-Gnango-Shop-Id`, `X-Gnango-Role` |
| Tenant | Never in the URL or body |
| IDs | UUIDv7 (sortable), as strings |
| Money | `{ "amount": 15000, "currency": "XOF" }`: `amount` in minor units (XOF francs, EUR/USD cents) |
| Dates | RFC 3339 UTC; shop timezone in shop settings for display and reporting |
| Pagination | cursor-based: `?limit=50&cursor=…` → `{ items, next_cursor }` |
| Filtering / sorting | `?category_id=…&q=…&sort=-created_at` |
| Idempotency | `Idempotency-Key` header **required** on POSTs that create sales, payments, refunds, returns, supplies receptions (mobile offline replay, client retries). Stored 24 h per shop; replays return the original response |
| Concurrency | `ETag` on resources; `If-Match` **required** on `PATCH`/`PUT`/`DELETE` of products, promotions, campaigns, settings → `412` on conflict |
| Errors | RFC 9457 `application/problem+json`: `type`, `title`, `status`, `detail`, `code` (`INSUFFICIENT_STOCK`), `trace_id`, `errors[]` for fields |
| i18n | `Accept-Language` (fr, en) for messages and generated documents |
| Long tasks | `202 Accepted` + `Location: /api/v1/jobs/{id}` (imports, exports, reports) |
| Request id | Gateway sets `X-Request-Id`; every response carries it and `traceparent`-derived `trace_id` |

## Versioning

| Level | Rule |
|---|---|
| **URL major version** | `/api/v1/…`. A breaking change ships as `/api/v2/<resource>` **in parallel**; both are routed by the gateway to the same or different service versions |
| What is breaking | removing/renaming a field or endpoint, changing a type or meaning, new required input, new enum value **in a request**, stricter validation. Not breaking: new optional fields/endpoints, new response enum values (clients must tolerate unknown values) |
| Deprecation | Old version responses carry `Deprecation: @<unix-ts>` (RFC 9745), `Sunset: <http-date>` (RFC 8594) and `Link: <…/docs/migrations/v2>; rel="deprecation"` |
| Support window | **Minimum 6 months** after the successor is GA, because mobile users update slowly. The mobile app sends `X-Client-Version`; the gateway reports usage per version (Grafana) so a version is only removed once traffic is ~0 |
| Forced upgrade | `GET /api/v1/meta/client-config` returns `min_supported_app_version`; the app shows an update screen below it |
| Inside a service | Routers live in `interfaces/api/v1/`, `interfaces/api/v2/`; both call the **same use cases**, differing only in schemas and mappers |
| Events | Same rules for RabbitMQ events: `….v1` routing key, additive changes only, `v2` published alongside `v1` during migration (see [overview](overview.md#messaging-with-rabbitmq)) |
| Contract tests | CI diffs each service's OpenAPI against `main` with `oasdiff breaking`; a breaking change in an existing version fails the pipeline |

## Caching

| Response type | Headers | Cached where |
|---|---|---|
| Catalogue lists, product detail, categories | `Cache-Control: private, max-age=30, stale-while-revalidate=300` + `ETag` | client; gateway `proxy-cache` keyed by shop + language |
| Excel templates, public images | `Cache-Control: public, max-age=86400, immutable` (versioned URLs) | gateway, CDN |
| Public receipt / wallet link | `Cache-Control: public, max-age=60` | gateway |
| Dashboards | `Cache-Control: private, max-age=60` + `ETag` | client; service Redis (pre-aggregates) |
| Stock levels at POS | `Cache-Control: no-cache` + `ETag` (cheap `304`) | revalidated every time |
| Mutations, payments, auth | `Cache-Control: no-store` | never |

- **Conditional requests everywhere:** `ETag` = `"<aggregate_version>"` (strong) or hash of the list query + max `updated_at` (weak). `If-None-Match` → `304` without body. Saves bandwidth on mobile networks.
- **Service-side Redis cache-aside** for hot reads and computed results (`product:{shop}:{id}`, `quote:{shop}:{hash}`, `authz:{user}:{shop}`), invalidated by RabbitMQ events and bounded by TTL.
- **Gateway purge:** catalog-service's event consumer calls the APISIX purge endpoint for affected product keys on `catalog.product.updated.v1`.
- Cache keys always include the shop; personal data is never stored in the gateway cache.
- Metrics: hit ratio per route and per Redis prefix on the Grafana API dashboard.

## Tracing

- **W3C Trace Context** on every hop: web/mobile OTel SDK creates the root span and sends `traceparent`; APISIX `opentelemetry` plugin continues it; FastAPI, httpx, SQLAlchemy, Redis and aio-pika instrumentations create child spans; RabbitMQ messages carry `traceparent` so consumer work appears **in the same trace** as the originating request.
- Span attributes: `gnango.shop_id`, `gnango.channel`, `http.route`, `messaging.destination`, `db.system`; no personal data.
- Every error response contains `trace_id`. Support pastes it into Grafana → Tempo to see the full path (gateway → sales → payment → Stripe → webhook → RabbitMQ → inventory).
- Logs are emitted via OpenTelemetry with the active `trace_id`/`span_id` and shipped to Loki; Grafana links trace ↔ logs ↔ metrics (exemplars).
- Sampling and pipeline: see [overview: observability](overview.md#observability-opentelemetry--grafana).

## Resources by service (R1 unless noted)

| Service | Endpoints (all under `/api/v1`) |
|---|---|
| account | `GET /me` · `GET /me/shops` · `POST /shops` · `GET/PATCH /shop` · `GET /members` · `POST /invitations` · `POST /invitations/{token}/accept` · `PATCH/DELETE /members/{id}` · `GET /authz` (gateway only) · `GET /meta/client-config` |
| catalog | `/products` (+ `/{id}/variants`, `/{id}/images`) · `/categories` · `/providers` · `GET /products/labels.pdf` |
| import | `GET /imports/templates/{entity}.xlsx` · `POST /imports` · `GET /imports/{id}` · `PUT /imports/{id}/mapping` · `POST /imports/{id}/commit` · `POST /exports` · `GET /jobs/{id}` |
| inventory | `/locations` · `GET /stock` · `GET /stock/movements` · `POST /stock/adjustments` · `/stock-counts` · `/supplies` · `POST /supplies/{id}/receive` · `GET /stock/availability` (internal) |
| sales | `/sales` · `GET /sales/{id}/receipt` · `/orders` (R2) · `/returns` · `POST /returns/{id}/approve` · `/customers` · `/cash-sessions` · `GET /sync/catalog` · `POST /sync/sales` |
| payment | `POST /payments` · `GET /payments/{id}` · `POST /payments/{id}/refunds` · `GET /customers/{id}/wallet` (R2) · `POST /webhooks/stripe` · `POST /webhooks/spi` (R2) |
| promotion | `/promotions` · `POST /quotes` (cart → prices + applied promotions) |
| marketing | `/campaigns` · `POST /campaigns/{id}/approve` · `POST /campaigns/{id}/posts/{post_id}/publish` · `GET /campaigns/{id}/share-kit` · `/newsletters` (R2) · `/segments` (R2) · `GET /unsubscribe/{token}` (public) |
| analytics | `GET /dashboards/home` · `/dashboards/sales-by-channel` · `/dashboards/customers-by-category` · `GET /reports/profit?period=week:2026-W49` · `GET /reports/profit/{id}.pdf` |
| shopify-connector (R2) | `POST /integrations/shopify/install` · OAuth callback · `DELETE /integrations/shopify` · `POST /webhooks/shopify/{topic}` |
| social-connector | `GET /integrations` · `POST /integrations/{meta,tiktok}/connect` · callbacks · `POST /webhooks/{meta,tiktok}` |
| admin (account + analytics) | `/admin/shops` · `/admin/plans` · `/admin/support-sessions` · `/admin/integrations/health` |

## Example

```http
POST /api/v1/sales
Authorization: Bearer eyJ…
X-Shop-Id: 0193a7d0-…
Idempotency-Key: 0193a7e2-5c1f-7b9e-a3c2-1d4e5f6a7b8c
traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
Content-Type: application/json

{
  "channel": "store",
  "lines": [{ "variant_id": "0193…", "quantity": 2 }],
  "promo_code": "NOEL10",
  "payments": [{ "method": "cash", "amount": { "amount": 20000, "currency": "XOF" } }]
}
```

```http
HTTP/1.1 201 Created
Location: /api/v1/sales/0193a7e3-…
ETag: "1"
Cache-Control: no-store
X-Request-Id: 7f3c…

{ "id": "0193a7e3-…", "status": "paid",
  "total": { "amount": 18000, "currency": "XOF" },
  "change_due": { "amount": 2000, "currency": "XOF" },
  "applied_promotions": [{ "code": "NOEL10", "amount": { "amount": 2000, "currency": "XOF" } }],
  "receipt_url": "https://app.gnango…/r/9fK2…" }
```

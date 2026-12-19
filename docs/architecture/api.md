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
| account | `GET /me` · `GET /me/shops` · `POST /shops` · `GET/PATCH /shop` · `GET /members` · `POST /invitations` (the link is also emailed when the account service has SMTP: `emailed`; same for `POST /admin/shops`) · `POST /invitations/{token}/accept` · `PATCH/DELETE /members/{id}` · `GET /shop/subscription` · `PUT /shop/payout-account` · `GET /shop/billing` · `POST /shop/billing/payments` · `GET /authz` (the gateway calls it before every shop request; the web app reads its own role and features from it) · `GET /meta/client-config` · `GET /meta/portfolio?token=` (public: the private portfolio's texts and data, only for a valid 24 h link token; `404 LINK_INVALID`, `410 LINK_EXPIRED`; no-store, noindex) · `POST /admin/portfolio-links` (platform admin: `{url, expires_at}`, a signed link valid 24 h; stateless, HMAC with `PORTFOLIO_LINK_SECRET`) · `GET /meta/countries` (public: currency, VAT and payout provider per country) |
| catalog | `/products` (+ `/{id}/variants`) · `POST /products/photos` (raw image body → `{url}`, then `PATCH /products/{id}` `images`) · `/categories` · `/providers` · `GET /products/labels.pdf` · `GET /media/{key}` (public, outside `/api/v1`, immutable) |
| import | `GET /imports/templates/{entity}.xlsx` · `POST /imports` · `GET /imports/{id}` · `PUT /imports/{id}/mapping` · `POST /imports/{id}/commit` · `POST /exports` · `GET /jobs/{id}` |
| inventory | `/locations` · `GET /stock` (`?category_id=` a category id or `none`) · `GET /stock/by-category` · `GET /stock/movements` · `POST /stock/adjustments` · `GET /stock/valuation` (cost fields need `catalog.cost.read`) · `/stock-counts` (`POST`, `GET`, `GET /{id}`, `PUT /{id}/lines`, `POST /{id}/validate` with If-Match, owners; `POST /{id}/cancel`) · `/transfers` (`POST`, `GET`) · `/reservations` (`POST` idempotent on `reference`, all lines or none, default 30 min; `GET /{id}`; `POST /{id}/confirm` turns it into a sale movement `order:{reference}`; `POST /{id}/release`) · `/supplies` · `POST /supplies/{id}/receive` · `POST /supplies/{id}/return` (If-Match, owners) · `GET /stock/availability` (internal) |
| sales | `/customers` (`GET ?q=`, `POST`, `GET /{id}`, `PATCH /{id}` with If-Match) · `PUT /customers/{id}/whatsapp-consent` `{granted}` · `POST /customers/{id}/whatsapp-consent/request` (opt-in message approved by Meta) · `GET/POST /public/webhooks/whatsapp` (Meta handshake; signed answers: yes, no, STOP) · `GET /whatsapp/news/audience` → `{audience}` (customers who agreed to WhatsApp news) · `POST /whatsapp/news` `{product_id}` → `{audience, sent, failed}` (announce a product, one Meta-approved template message per customer whose consent is `granted`; owner, `marketing.campaigns.publish`; Idempotency-Key, a retry never sends twice; up to 500 customers; `404` unknown product, `422 PRODUCT_INACTIVE`, `502 WHATSAPP_UNAVAILABLE` when WhatsApp is not set up) · `GET /admin/customers` (`?q=`, platform admin: every shop's customers with `shop_name` and `person_id`) · `GET /admin/customers/{id}` (+ the same person's records in other shops) · `GET /orders` (`?status=&channel=&customer_id=`) · `GET /orders/{id}` · `POST /orders/{id}/cancel` · `GET /payments` · `GET /sales` (`?channel=&customer_id=`) · `GET /sales/{id}` · `POST /sales` (in-shop sale, Idempotency-Key) · `POST /sales/checkout` (a vendor rings up products and quantities: units held, `token` of the payment page; paid → sale and stock out, failed or expired → hold released; Idempotency-Key) · public, no token: `GET /public/shops/{shop}/products/{product}` · `GET /public/shops/{shop}/catalog` (the shop's products on sale with their lowest price, `available`, `category_id`, the `categories` that hold an item with their parents, `methods`; the page `/c/{shop}` filters by category and price) · `GET /public/shops/by-slug/{slug}` (`{shop_id, name, slug}`: a shop's address `<slug>.<domain>` resolves to its catalogue; `404` unknown) · `GET /public/shop-domains/ask?domain=` (Caddy on-demand TLS: `200` only for `<known slug>.<SHOP_DOMAIN>`) · `GET /public/shops/{shop}/catalog/qr.svg` (QR of the catalogue page) · `GET /public/share/{shop}` (`?ch=`: preview card with Open Graph tags for the whole catalogue, then redirects to `/c/{shop}`) · `POST /public/shops/{shop}/orders` (Idempotency-Key; one article `variant_id`+`quantity`, or a cart `lines` `[{variant_id, quantity}]`, 20 lines and `max_units` (20) units at most, the same article merged, `422 INVALID_QUANTITY` beyond; the catalogue lists each item's `variants` and the shop's `delivery_fee`, `free_delivery_from`, `express_fee`, `pay_on_delivery`, `collects_email`, `max_units` so the cart page can total it; `delivery` `{line, city, country?, landmark?}` required: shown to the shop on the order and to the customer on their payment page) · `GET /public/orders/{token}` (`seconds_left` by the server clock) · `GET /public/orders/{token}/qr.svg` (QR code of the payment page) · `PUT /orders/{id}/shipment` `{carrier, tracking_code, tracking_url?}` (owner or seller; a paid delivered order: `422` otherwise or for a non-https link; the customer is emailed through `sales.order.shipped.v1`, giving the same values again sends nothing; the order then carries `carrier`, `tracking_code`, `tracking_url`, `shipped_at`, also on the customer's `GET /public/orders/{token}`) · `email` and `language` (`fr`/`en`) on `POST /public/shops/{shop}/orders` and `POST /sales/checkout` (the email is required where the storefront says `collects_email`, i.e. Europe shops: `422 EMAIL_REQUIRED` / `INVALID_EMAIL`; the buyer's `email` is shown to the shop only) · `PUT /orders/{id}/courier` `{phone, fee}` (owner; paid on delivery only: the courier's SPI number and what they are paid, set before their link exists; `422` once the order is paid or closed or when `fee` exceeds the total) · `POST /orders/{id}/courier/settled` (owner; the shop paid the courier, only once the customer has paid; nothing is sent by Gnango) · `courier_phone`/`courier_fee` on `POST /sales/checkout` (required with `pay_on_delivery`) · `GET /public/deliveries/{token}` (courier page: customer contact, address, amount to collect with the delivery fee, status; `token` is the order's `courier_token`, only returned once the courier is set, never the customer's; `404` before; no-store; never shows the courier's pay) · `GET /public/deliveries/{token}/qr.svg` (SPI payment QR for the customer to scan; `404` once paid or closed) · `POST /public/deliveries/{token}/delivered` `{cash}` (the courier hands the order over, no account: `cash: true` when they took the money, the order is then paid in cash (sale, receipt, stock out) and delivered, a pending SPI payment is cancelled so the customer cannot pay twice; `cash: false` only marks an order already paid by SPI as delivered, `422` when nothing was paid; a second tap changes nothing; the page and `GET /orders/{id}` carry `delivered_at`, the courier page `payment_method`) · `pay_on_delivery: true` on `POST /public/shops/{shop}/orders` and `POST /sales/checkout` (Côte d'Ivoire shops with SPI only: a delivery address is required, the hold lasts 24 h, the order exposes `courier_token` to the owner; `422 PAY_ON_DELIVERY_UNAVAILABLE` elsewhere) · `POST /public/orders/{token}/payments` · `GET /public/receipts/{token}` · `GET /public/receipts/{token}/pdf` · `/returns`, `/cash-sessions`, `/sync/*` (R2) |
| payment | `POST /payments` · `GET /payments/{id}` · `POST /payments/{id}/refunds` · `GET /customers/{id}/wallet` (R2) · `POST /webhooks/stripe` · `POST /webhooks/spi` (R2) |
| promotion | `/promotions` · `POST /quotes` (cart → prices + applied promotions) |
| sales (webhooks, not in the OpenAPI) | `POST /public/webhooks/stripe` (signed `Stripe-Signature`, events on connected accounts) · `POST /public/webhooks/spi` (signed by the SPI participant): 404 when the provider is not configured, 400 on a bad signature, 200 otherwise (retries stop) |
| sales (public) | `GET /public/payments/{id}/qr.svg?t={token}`: the QR code of a pending payment's checkout, to pay from another device |
| catalog (import) | `POST /imports?filename=&kind=&apply=&mapping=` (owner; raw CSV/XLSX body, ≤ 10 MB, ≤ 2 000 rows): without `apply` a plan (one row per line: create / update / skip / error, mapping used, unmapped headers, `opening_stock`: variants whose `stock_initial` / `prix_achat` are sent to inventory through `catalog.product.opening-stock.v1`); with `apply=true` imported in one transaction, only if no error |
| marketing | `GET /campaigns` (`?supply_id=`) · `POST /campaigns` (prepare for an older supply, owner) · `GET /campaigns?product_id=` · `POST /campaigns` `{product_id}` (a product's own post, owner) · `GET /campaigns/{id}` (with each item's payment link) · `POST /campaigns/{id}/publish` (owner, If-Match, `{channels}`) · `GET /shop/channels` · `GET /shop/social-accounts` · `POST /shop/social-accounts/connect` `{provider: meta|tiktok}` → `{authorize_url}` · `POST /shop/social-accounts/connect/callback` `{code,state}` → signed ticket + the accounts the person administers · `POST /shop/social-accounts/link` `{ticket,account_id,channels}` (If-Match) · `DELETE /shop/social-accounts/{channel}` (If-Match) · `PUT /shop/whatsapp-group` `{link}` (invite link of the group used to test posts; `https://chat.whatsapp.com/…` or empty); all need `marketing.channels.manage` (owners); state and ticket are HMAC-signed, bound to shop and user, valid 10 min; one Gnango shop per id, `409 SOCIAL_ACCOUNT_TAKEN` · `GET/PUT /admin/shops/{id}/channels` (admin, same ids and the WhatsApp Channel and other network pages, for support; `meta_access_token` is write-only: omitted keeps the stored token, empty removes it); the owner's sign-in stores the shop's own long-lived Meta token (sealed with `SOCIAL_ENCRYPTION_KEYS`, never returned; responses carry `meta_token_set`, `meta_token_hint`, `meta_token_expires_at`), renewed by the marketing worker 10 days before it ends, removed when both Meta channels are unlinked · `GET /campaigns/{id}/share-kit` · `/newsletters` (R2) · `/segments` (R2) · `GET /unsubscribe/{token}` (public) |
| analytics | `GET /dashboards/home` · `/dashboards/sales-by-channel` · `/dashboards/customers-by-category` · `GET /reports/profit?period=week:2026-W49` · `GET /reports/profit/{id}.pdf` |
| shopify-connector (R2) | `POST /integrations/shopify/install` · OAuth callback · `DELETE /integrations/shopify` · `POST /webhooks/shopify/{topic}` |
| social-connector | `GET /integrations` · `POST /integrations/{meta,tiktok}/connect` · callbacks · `POST /webhooks/{meta,tiktok}` |
| admin (account + analytics) | `/admin/shops` (+ `/{id}/subscription`, `/{id}/suspension`, `/{id}/payments`) · `/admin/plans` · `/admin/integrations` · `/admin/support-sessions` · `/admin/integrations/health` |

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

Public endpoints (`/api/v1/public/*`) are reached by product id or unguessable token, need no token, and never return a customer's full phone or social account. The gateway must rate-limit them (APISIX `limit-req`) before production. See ADR-0011.

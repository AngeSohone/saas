# Architecture overview

Gnango is a set of **microservices**, one per bounded context, communicating **asynchronously through RabbitMQ** (domain events) and synchronously through REST only where a user is waiting for an answer. Identity is handled by **Keycloak**. All traffic from clients enters through an **API gateway**. All signals (traces, metrics, **logs**) go through **OpenTelemetry** to **Grafana**.

## Containers (C4 level 2)

```mermaid
flowchart LR
  user([Owner / Vendor / Admin]) --> web[Web app<br/>React + TS]
  user --> mobile[Mobile app<br/>Expo, offline POS]
  web & mobile -- OIDC PKCE --> kc[Keycloak<br/>realm gnango<br/>Google as IdP]
  kc -. brokered login .-> google[(Google)]
  web & mobile -- HTTPS + JWT --> gw[API gateway<br/>APISIX: JWT check, versioning,<br/>cache, rate limit, tracing]

  subgraph Services
    acc[account-service<br/>shops · members · plans]
    cat[catalog-service<br/>products · categories · providers]
    inv[inventory-service<br/>stock · supplies · counts]
    sal[sales-service<br/>orders · sales · returns · customers]
    pay[payment-service<br/>payments · refunds · wallet/cashback]
    prm[promotion-service<br/>promotions · discounts · quotes]
    mkt[marketing-service<br/>campaigns · newsletters · segments]
    ana[analytics-service<br/>dashboards · profit reports]
    imp[import-service<br/>Excel/CSV import · export]
    ntf[notification-service<br/>email · push · WhatsApp msgs]
    shp[shopify-connector]
    soc[social-connector<br/>Meta · TikTok]
  end

  gw --> acc & cat & inv & sal & pay & prm & mkt & ana & imp
  acc & cat & inv & sal & pay & prm & mkt & ana & imp & ntf & shp & soc <--> mq{{RabbitMQ<br/>exchange gnango.events}}
  Services --- redis[(Redis<br/>cache)]
  Services --- pg[(PostgreSQL<br/>one database per service)]
  cat & imp & mkt --- s3[(Object storage<br/>MinIO/S3)]

  pay <-- webhooks --> stripe[(Stripe)] & spi[(SPI participant)]
  shp <-- webhooks --> shopify[(Shopify)]
  soc --> meta[(Meta Graph / WhatsApp Cloud)] & tiktok[(TikTok Shop)]
  ntf --> email[(Email provider)] & push[(Expo push)]

  Services & gw & mq -- OTLP traces · metrics · logs --> otel[OTel Collector] --> grafana[(Grafana<br/>Tempo · Prometheus/Mimir · Loki)]
```

## Services

| Service | Owns (bounded context) | Publishes | Consumes | Sync API used by |
|---|---|---|---|---|
| **account-service** | shops, memberships (owner/vendor), invitations, settings, subscriptions; syncs users/roles with Keycloak | `account.shop.*`, `account.member.*` | `payment.subscription.*` | gateway (authz), all clients |
| **catalog-service** | products, variants, categories, providers, sale prices, images | `catalog.product.*`, `catalog.category.upserted.v1`, `catalog.provider.*` | `account.shop.*` (currency, tax), `inventory.stock.changed` (average-cost projection), `import.batch.*` | clients |
| **inventory-service** | locations, stock items, movements, supplies, counts, reservations | `inventory.supply.received`, `inventory.stock.changed`, `inventory.stock.low`, `inventory.reservation.held|refused|expired` | `account.shop.*`, `catalog.product.*` (labels, minimum stock), `sales.order.placed|paid|cancelled` (reserve, sell, release); later `sales.return.accepted` | clients |
| **sales-service** | orders, sales, receipts, customer book, payments until payment-service (ADR-0011); later returns, consent, cash sessions | `sales.sale.completed`, `sales.order.*`, `sales.payment.confirmed`, `sales.return.accepted`, `sales.customer.*` | `account.shop.*`, `catalog.product.*`, `inventory.stock.changed`, `inventory.reservation.*` (local projections); later `payment.payment.*`, `payment.refund.*`, `shopify.order.*`, `social.order.*` | clients, public pages |
| **payment-service** | payments, refunds, wallets/cashback, Stripe + SPI adapters, platform billing | `payment.payment.confirmed|failed`, `payment.refund.completed`, `payment.cashback.*`, `payment.subscription.*` | `sales.sale.completed`, `sales.return.accepted` | clients (start payment) |
| **promotion-service** | promotions, promo codes, pricing quotes | `promotion.promotion.*` | `catalog.product.*`, `sales.sale.completed` (usage count) | sales-service, clients (`/quote`) |
| **marketing-service** | campaigns, channel posts, newsletters, segments | `marketing.campaign.*`, `marketing.post.publish_requested`, `marketing.newsletter.*` | `inventory.supply.received`, `sales.customer.*`, `analytics.segment.refreshed`, `social.post.*` | clients |
| **analytics-service** | read models, dashboards, weekly/monthly profit reports, RFM segments | `analytics.report.ready`, `analytics.segment.refreshed` | **all** business events | clients |
| **import-service** | file upload, column mapping, preview, commit jobs, exports, Excel templates | `import.batch.committed` (+ commands to catalog/inventory) | `*.import_result` | clients |
| **notification-service** | email, push, transactional WhatsApp, in-app notifications | none | `inventory.stock.low`, `analytics.report.ready`, `account.member.invited`, `sales.sale.completed` (receipts), `marketing.newsletter.send_requested` | none |
| **shopify-connector** | Shopify OAuth, mapping table, sync, webhooks | `shopify.order.*`, `shopify.refund.*` | `catalog.product.*`, `inventory.stock.changed`, `payment.refund.completed` | clients (connect) |
| **social-connector** | Meta (FB/IG/WhatsApp) & TikTok OAuth, catalogue sync, post publishing | `social.post.published|failed`, `social.order.*` | `marketing.post.publish_requested`, `catalog.product.*`, `inventory.stock.changed` | clients (connect) |

Rules:

- **Database per service.** One PostgreSQL database (and DB role) per service on a shared cluster. No service reads another's tables. Data needed from another context is either kept as a local projection fed by events (preferred) or fetched via its API.
- **Each service is a Clean Architecture app** following the [shared standards](../../../docs/architecture/clean-architecture.md): `domain / application / infrastructure / interfaces`, its own tests, image, Kustomize base and Alembic migrations.
- **Start with fewer deployables if needed:** `promotion-service` may live inside `sales-service`, and the two connectors in one `connector-service`, until load or team size justifies splitting. The boundaries (packages, events, DBs) stay the same.

## Messaging with RabbitMQ

```text
producer service                                 RabbitMQ                              consumer service
┌──────────────────────┐   outbox relay   ┌──────────────────────────────┐      ┌──────────────────────────┐
│ use case             │  (publisher      │ topic exchange gnango.events │      │ queue <svc>.events        │
│  └─ save aggregate   │   confirms)      │   routing key                │ ───► │  (quorum, bound to keys)  │
│  └─ insert outbox ───┼────────────────► │   catalog.product.updated.v1 │      │ consumer → inbox dedupe   │
│     (same tx)        │                  └──────────────────────────────┘      │  → handler (idempotent)   │
└──────────────────────┘                    │ dead-letter: gnango.dlx      │      └──────────────────────────┘
                                            └─ <svc>.events.retry.{10s,1m,10m} → <svc>.events.dlq
```

| Concern | Decision |
|---|---|
| Topology | One topic exchange `gnango.events`; routing key `<context>.<aggregate>.<event>.v<major>`; one durable **quorum queue** per consumer service (`inventory.events`), bound only to the keys it needs. Work queues per service for internal jobs (`import.jobs`, `marketing.publish`) |
| Delivery | At-least-once. **Transactional outbox** in the producer DB + relay with publisher confirms; **inbox table** (message id) in the consumer for deduplication; handlers idempotent |
| Retries | Delayed retry queues with TTL (10 s, 1 min, 10 min) via dead-letter exchange, then parking queue `*.dlq` + Grafana alert. Poison messages never block a queue |
| Ordering | Not guaranteed globally; events carry `aggregate_version`; consumers ignore stale versions. Per-aggregate ordering where needed via single-active-consumer queues |
| Message format | CloudEvents 1.0 JSON envelope: `id`, `source`, `type` (= routing key), `time`, `subject` (aggregate id), `shop_id` extension, `traceparent` extension, `data` |
| Schemas | JSON Schema per event type, versioned in `contracts/events/`, documented with **AsyncAPI**; contract tests in CI for producers and consumers |
| Event versioning | Additive changes keep `v1`. A breaking change publishes `v2` **alongside** `v1` until every consumer migrated |
| Commands | Rare; sent to a service's command queue (`payment.commands`) with reply via events, never RPC over RabbitMQ for user-facing requests |
| Scheduled jobs | Kubernetes CronJobs publish commands (`analytics.generate_weekly_reports`), executed by the owning service's workers |
| Client | `aio-pika` behind a `MessageBus` port; OpenTelemetry instrumentation propagates trace context in message headers |

### Main flows (choreography)

```text
Supply received
  inventory: Supply.receive() ─► inventory.supply.received.v1
     ├─► catalog: update cost price projection
     ├─► marketing: generate campaign drafts ─► marketing.campaign.drafted.v1 ─► notification: "Campaign ready"
     ├─► analytics: stock & purchase read models
     └─► shopify/social connectors (via inventory.stock.changed.v1): push stock

Sale at the counter (online)
  client ─► gateway ─► sales: POST /v1/sales (sync: promotion quote, inventory availability)
  sales ─► payment: POST /v1/payments (sync: create Stripe/SPI request, returns QR/link)
  Stripe/SPI webhook ─► payment ─► payment.payment.confirmed.v1 ─► sales: Sale.complete() ─► sales.sale.completed.v1
  (today, ADR-0011: payment link ─► sales: sales.order.placed.v1 ─► inventory reserves ─► inventory.reservation.held.v1 ─►
   customer pays through sales' PaymentGateway ─► sales.order.paid.v1 ─► inventory sale movement; the receipt is numbered in sales)
     ├─► inventory: decrement stock    ├─► payment: schedule cashback
     ├─► promotion: usage count       ├─► analytics, notification (receipt)

Return & refund (process manager in sales-service)
  sales: Return.approve() ─► sales.return.accepted.v1
     ├─► inventory: restock / loss
     └─► payment: refund ─► payment.refund.completed.v1 ─► sales: Return.complete()
           (on payment.refund.failed ─► sales flags return for owner action)
```

## Identity and access with Keycloak

- **Keycloak** (realm `gnango`) is the OpenID Provider. **Google is configured as an identity provider** in Keycloak (brokered login, "Continue with Google" is the only button). Keycloak issues the tokens; services never talk to Google.
- Clients: `gnango-web` and `gnango-mobile` (public, auth code + PKCE), `gnango-gateway` (confidential, token introspection optional), one confidential client per service for **service-to-service** calls (client-credentials grant, audience-restricted).
- Platform role `admin` is a Keycloak realm role. **Shop membership and shop roles (`owner`, `vendor`) are owned by account-service**, because they're business data (invitations, ownership invariants, plan limits).
- Request authorisation: the gateway validates the JWT (signature via Keycloak JWKS, issuer, audience, expiry), then calls account-service `/v1/authz` (cached 60 s in Redis, invalidated by `account.member.*` events) to resolve the `X-Shop-Id` chosen by the client into `{shop_id, role, permissions}`, injected as `X-Gnango-Shop-Id` / `X-Gnango-Role` headers. Services **re-validate the JWT** (defense in depth) and only accept these headers from the gateway (NetworkPolicy + mTLS in mesh, if available).
- Details in [security.md](security.md) and [ADR-0006](../adr/0006-keycloak-identity.md).

## API gateway

**Apache APISIX** (OSS) in front of all services ([ADR-0007](../adr/0007-api-gateway-versioning-cache.md)):

| Function | How |
|---|---|
| Routing & **versioning** | `/api/v1/<resource>` → service route; `v2` routes added side by side; `Deprecation`/`Sunset` headers on old versions |
| Authentication | `openid-connect` / `jwt` plugin against Keycloak JWKS |
| Authorisation context | `forward-auth` to account-service `/v1/authz` (cached) |
| **Caching** | `proxy-cache` for cacheable GETs (`Cache-Control: public`), keyed by path + query + `X-Gnango-Shop-Id` + `Accept-Language` |
| Rate limiting | `limit-count` per user and per shop; stricter on auth and webhooks |
| **Tracing** | `opentelemetry` plugin: starts/continues W3C `traceparent`, exports to the collector |
| Other | CORS, request size limits, request id (`X-Request-Id`), gzip/brotli |

Webhooks (Stripe, SPI, Shopify, Meta, TikTok) enter through dedicated gateway routes without JWT; signature verification happens in the receiving service.

## Caching strategy

| Layer | What | Invalidation |
|---|---|---|
| Client | TanStack Query cache (web/mobile), offline SQLite catalogue on mobile | `ETag` revalidation, sync cursor |
| HTTP | `ETag` + `Cache-Control` on GETs; `304 Not Modified` | ETag = aggregate version |
| Gateway | `proxy-cache` for catalogue lists, public receipts, Excel templates, dashboard tiles (short TTL) | TTL (30 s–10 min); purge API called by event consumers for catalogue |
| Service | **Redis** cache-aside for hot reads: product by id, price quotes, authz decisions, dashboard aggregates | Event-driven: consumers of `catalog.product.updated`, `promotion.*`, `account.member.*` delete keys; plus TTL as safety |
| Read models | analytics-service pre-aggregated tables | rebuilt by events / nightly |

Rules: keys always include `shop_id`; never cache personal data in the gateway; never cache responses with `Authorization`-dependent content unless the key includes shop and role; stock quantities shown at POS are never served from a cache older than 30 s.

## Observability: OpenTelemetry → Grafana

**All logs, traces and metrics are emitted with OpenTelemetry and exported via OTLP to the OpenTelemetry Collector, which forwards them to Grafana's backends.** No sidecar log scraping: logs are shipped over OTLP like the other signals.

```text
web/mobile (OTel JS/RN SDK: traces + errors) ─┐
APISIX (opentelemetry plugin) ────────────────┤
services: FastAPI, SQLAlchemy, httpx, aio-pika,├─ OTLP ─► OTel Collector ─┬─► Tempo       (traces)
          redis, logging (OTel log bridge) ───┤         (k8s attributes,  ├─► Prometheus/Mimir (metrics)
RabbitMQ (Prometheus plugin, scraped by coll.)┘          batching, PII    └─► Loki        (logs)
Keycloak (metrics + event logs) ──────────────┘          redaction)                 │
                                                                                  Grafana
```

- **Tracing:** W3C Trace Context end to end, from the browser/app through the gateway, every service, **across RabbitMQ** (`traceparent` in message headers / CloudEvents extension; consumer spans linked to producer spans), to external API calls. Sampling: parent-based, 100 % for errors and slow requests (tail sampling in the collector), 10 % otherwise in prod.
- **Logs:** Python `logging` → OTel log bridge (`opentelemetry-sdk` LoggingHandler) → OTLP. Every record carries `trace_id`, `span_id`, `service.name`, `service.version`, `deployment.environment`, `shop_id` (as attribute, never in the message). Structured fields, no personal data (phone/email redacted by a collector processor as a safety net). Stdout logging stays for `kubectl logs` but isn't collected.
- **Metrics:** RED per endpoint and per consumer (rate, errors, duration), queue depth/age, outbox lag, DLQ size, cache hit ratio, business counters (`gnango_sales_total{channel}`, `gnango_campaigns_published_total{channel}`).
- **Grafana:** trace ↔ log ↔ metric correlation (exemplars, `trace_id` links); dashboards and alerts as code in `observability/` ([shared docs](../../../docs/deployment/kubernetes.md#observability)).

## Repository layout (monorepo)

```text
gnango/
├── services/
│   ├── account/      {src/{domain,application,infrastructure,interfaces}, tests, migrations, Containerfile}
│   ├── catalog/  inventory/  sales/  payment/  promotion/
│   ├── marketing/  analytics/  import/  notification/
│   ├── shopify-connector/  social-connector/
├── libs/python/
│   ├── gnango-kernel/      # Money, Currency, ShopId, DomainEvent, Clock, errors
│   ├── gnango-messaging/   # MessageBus port, aio-pika adapter, outbox relay, inbox, CloudEvents
│   ├── gnango-web/         # FastAPI app factory: auth, problem+json, versioning, ETag, OTel setup
│   └── gnango-testing/     # fakes, RabbitMQ/Postgres testcontainers fixtures, contract helpers
├── contracts/
│   ├── openapi/            # generated per service, merged for the gateway & clients
│   └── events/             # JSON Schemas + asyncapi.yaml
├── web/                    # React + Vite + TS
├── mobile/                 # Expo
├── packages/  {api-client, ui-tokens}
├── gateway/                # APISIX routes/plugins (declarative, GitOps)
├── keycloak/               # realm export (clients, roles, IdP config without secrets), themes
├── excel-templates/
├── observability/  {dashboards, alerts, collector}
├── kubernetes/     {base/<service>, platform/{rabbitmq,keycloak,apisix,redis,otel}, overlays/{dev,staging,prod}}
├── terraform/      {modules, envs/{dev,staging,prod}}
├── .gitlab-ci.yml  # child pipelines per changed service
└── docs/
```

`uv` workspace for Python services and libs; `pnpm` workspace for web, mobile and packages. CI builds and deploys **only the services whose paths changed** (GitLab `rules:changes` + child pipelines). Each service has its own image in Harbor and its own version.

## Technology choices

| Concern | Choice |
|---|---|
| Services | Python 3.13, FastAPI, SQLModel/SQLAlchemy 2, Alembic, Pydantic v2 |
| Messaging | **RabbitMQ 4** (quorum queues), `aio-pika`, transactional outbox/inbox, CloudEvents |
| Identity | **Keycloak 26** (Google IdP, PKCE, client credentials) |
| Gateway | **Apache APISIX** (OIDC, forward-auth, proxy-cache, limit-count, opentelemetry plugins) |
| Cache | **Redis 7** (cache-aside, authz cache), HTTP ETag/Cache-Control |
| Databases | PostgreSQL 16, one database per service, RLS on `shop_id` |
| Storage | MinIO / S3 |
| Web | React 19, TypeScript, Vite, TanStack Router/Query, Tailwind + shadcn/ui, react-i18next, ECharts |
| Mobile | Expo, Expo Router, TanStack Query, expo-sqlite (offline POS), expo-camera, EAS Build |
| Observability | OpenTelemetry SDKs + Collector → Grafana (Tempo, Prometheus/Mimir, Loki) |
| Platform | Podman, Harbor, GitLab CI, Kubernetes + Argo CD, Vault, Terraform |

## Multi-tenancy

- Shared databases, `shop_id` on every tenant row, in every service ([ADR-0002](../adr/0002-multi-tenancy.md)).
- `shop_id` comes from the gateway-resolved context (validated membership), never from the request body. Events carry `shop_id`; consumers set it before touching data.
- Repositories require a `ShopId`; **PostgreSQL RLS** (`SET LOCAL app.shop_id`) as second barrier; cross-tenant contract tests per repository.

## Money and currencies

- `Money` = `amount_minor BIGINT` + `currency CHAR(3)` (`XOF`, `EUR`, `USD`) from `gnango-kernel`; XOF exponent 0, EUR/USD exponent 2.
- Shop base currency for reports; each document stores the rate it used. EUR↔XOF fixed at **655.957**; USD daily rate.
- The existing code's `Currency` values (`"Euro"`, `"FCFA"`, `"US Dollar"`) map to ISO codes in the data migration.

## Offline mobile POS

- Catalogue, prices, promotions and customers cached in SQLite (delta sync with `ETag`/cursor via `GET /api/v1/sync/catalog`).
- Offline sales get a client UUID + `Idempotency-Key`; pushed to sales-service when online; stock conflicts are flagged, never rejected.
- Only cash and store credit work offline.

## Resilience

- Sync calls (sales → promotion, sales → inventory, sales → payment): timeouts (≤ 2 s), retries with jitter on idempotent calls, circuit breaker; POS falls back to the last cached price and to "stock unknown, sell anyway (flagged)".
- Every consumer is idempotent; every external call has an idempotency key.
- RabbitMQ: 3-node cluster, quorum queues; services keep publishing to the outbox during a broker outage and catch up afterwards.
- Keycloak: 2+ replicas, its own PostgreSQL DB; access tokens 5 min, so a short Keycloak outage doesn't log anyone out.

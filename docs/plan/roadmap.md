# Roadmap

Releases match [vision-and-scope](../product/vision-and-scope.md#release-scope). Durations assume a small team (2 backend, 1 web, 1 mobile, part-time design/QA). Re-estimate after M0.

```mermaid
gantt
  dateFormat YYYY-MM-DD
  title Gnango plan (indicative)
  section Foundation
  M0 Platform & walking skeleton     :m0, 2027-01-04, 4w
  section R1 MVP
  M1 Catalog, import, inventory      :m1, after m0, 5w
  M2 Sales, POS, payments, returns   :m2, after m1, 5w
  M3 Campaigns, dashboards, reports  :m3, after m2, 4w
  M4 Hardening & pilot shops         :m4, after m3, 3w
  section R2 Channels
  M5 SPI reconciliation, cashback, newsletter :m5, after m4, 5w
  M6 Shopify, Meta auto-publish      :m6, after m4, 6w
  section R3 Growth
  M7 TikTok, rules engine, forecast  :m7, after m6, 6w
```

## M0: Platform and walking skeleton (4 weeks)

Goal: one request goes from the mobile/web app through Keycloak, the gateway, two services and RabbitMQ, and is visible end to end in Grafana.

- [ ] Monorepo: `uv` workspace (services + libs), `pnpm` workspace (web, mobile, packages), Makefile, pre-commit, `.gitlab-ci.yml` with child pipelines per service
- [ ] `libs/python`: `gnango-kernel` (Money, ShopId, events), `gnango-messaging` (outbox/inbox, aio-pika, CloudEvents), `gnango-web` (app factory, JWT validation, problem+json, versioning, ETag, OTel), `gnango-testing`
- [ ] **Start SPI participant talks** (Q3) and legal/hosting review for the five countries (Q14, Q15): both are on the critical path
- [ ] Platform in dev cluster via Terraform + Argo CD: PostgreSQL, RabbitMQ cluster, Redis, Keycloak (realm from `keycloak/`, Google IdP), APISIX, MinIO, OTel Collector → Grafana (logs, traces, metrics)
- [ ] Harbor project + robots, Vault paths, GitLab variables (Terraform)
- [ ] account-service: shops, memberships, invitations, `/authz`; Keycloak event listener → `account.user.registered`
- [ ] catalog-service skeleton (create/list product) publishing `catalog.product.created.v1`, analytics-service consuming it
- [ ] Web: login with Google via Keycloak, shop creation wizard step 1, product list. Mobile: login + product list
- [ ] Contract pipeline: OpenAPI merge + `oasdiff`, event JSON Schemas + AsyncAPI, generated TS client
- [ ] Testing: testcontainers for Postgres + RabbitMQ + Keycloak; cross-tenant contract test
- **Exit:** trace of "create product" visible in Tempo across gateway → catalog → RabbitMQ → analytics, logs correlated in Loki.

## M1: Catalog, Excel import, inventory (5 weeks), R1

- [ ] CAT-01..05: products/variants/categories/providers, images to MinIO, labels PDF
- [ ] IMP-01..03: templates, upload, auto-mapping, preview, commit, export (import-service)
- [ ] SUP-01, SUP-02: supplies, reception, weighted-average cost, `inventory.supply.received.v1`
- [ ] INV-01..05: stock items, movements, low-stock alert, stock count (mobile scan)
- [ ] Web: onboarding wizard with Excel import; mobile: receive supply by scanning
- **Exit:** a pilot shop imports its real Excel catalogue and receives a supply in < 15 min unaided.

## M2: Sales, POS, payments, returns (5 weeks), R1

- [ ] SAL-01..04, 06, 07: POS web + mobile, offline sales sync, customers, receipts (PDF + WhatsApp share link)
- [ ] PAY-01..04: cash, cash-up; payment methods routed by shop market
- [ ] **SPI adapter** (UEMOA) against the participant sandbox, or `FakeSpiGateway` if not yet available; production certification as soon as the participant allows
- [ ] **Stripe Connect** (Europe / rest of world): Express onboarding, Payment Link / QR, webhooks, refunds
- [ ] PRM-01, 02, 04: discounts, promotions, quote endpoint, margin guard
- [ ] RET-01..03: returns, refunds (SPI transfer, Stripe, cash, store credit), approval threshold
- [ ] Saga tests: sale ↔ payment ↔ inventory; return ↔ refund
- **Exit:** a full day of real sales on mobile POS including offline period, with correct stock and cash-up.

## M3: Campaigns, dashboards, weekly report (4 weeks), R1

- [ ] CMP-01..03: campaign drafts on `inventory.supply.received`, template copy FR/EN, approval, share kit (images + text, native share), click-to-chat attribution
- [ ] DSH-01, 02 (store + online + manual social channels), 03, 05, weekly DSH-04 with deterministic recommendations
- [ ] notification-service: push, email (transactional), in-app
- **Exit:** owner receives a weekly report with ≥ 3 relevant recommendations on pilot data.

## M4: Hardening and pilot (3 weeks), R1 GA

- [ ] Load test (k6): 200 concurrent POS, 50 sales/s burst; RabbitMQ failover drill; Keycloak outage drill
- [ ] Security: ASVS L2 checklist, pen-test of auth/tenant isolation, secrets rotation
- [ ] Backups + restore test per database; runbooks; Grafana SLO dashboards and alerts
- [ ] Usability tests with 5 shop owners (release gate in [ux-principles](../product/ux-principles.md#validating-easy-to-use))
- [ ] Data migration from the existing gnango application, if it has production users ([existing-codebase](existing-codebase.md))
- [ ] App store / Play Store release (EAS)
- **Exit:** R1 GA with 5–10 pilot shops.

## M5: SPI reconciliation, cashback, newsletter (5 weeks), R2

- [ ] SPI: reconciliation from participant statements, multi-participant routing if one participant doesn't cover all five countries; subscription billing in XOF via SPI
- [ ] RET-04, 05: cashback wallet, availability/expiry jobs
- [ ] NEW-01: segments (RFM), email newsletter editor, consent and unsubscribe, results
- [ ] DSH-04 monthly report, PRM-05 promotion performance, SUP-04 provider payables

## M6: Shopify and Meta (6 weeks, in parallel with M5), R2

- [ ] shopify-connector: install, catalogue match, stock push, order webhooks, refunds both ways, privacy webhooks; Shopify app review
- [ ] social-connector: Facebook Page + Instagram publishing, Meta catalogue sync, WhatsApp Cloud API templates (receipts, newsletter); Meta app review (start early, 2–6 weeks)
- [ ] CMP-04, 05: auto-publish, campaign results; SAL-05, INV-06: online orders + reservations

## M7: Growth (6 weeks), R3

- [ ] TikTok Shop (if available in target markets) or share-mode only
- [ ] PRM-03 rules engine (bundles, BXGY, tiers); forecasting; supply from photo (OCR); Stripe Terminal; WhatsApp broadcast newsletter; multi-shop owner

## Cross-cutting, every milestone

- Test-first, coverage floors, contract tests (OpenAPI, events) ([shared standards](../../../docs/testing/strategy.md))
- Each new endpoint: versioned under `/api/v1`, ETag/cache headers decided, traced; each new event: JSON Schema + AsyncAPI entry
- Grafana dashboards/alerts updated in `observability/` with the feature
- Docs: requirement IDs ticked, glossary updated, ADR for structural decisions

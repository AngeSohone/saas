# Gnango Architecture Decision Records

Format and rules: [shared ADR guide](../../../docs/adr/README.md). Shared platform decisions (Clean Architecture + DDD, TDD, Podman/Kubernetes/Terraform, Vault/Harbor/GitLab/Grafana) apply and are not repeated here.

| # | Decision | Status |
|---|---|---|
| [0001](0001-microservices-and-stack.md) | Microservices per bounded context; Python/FastAPI services, React web, Expo mobile, monorepo | Accepted |
| [0002](0002-multi-tenancy.md) | Shared database per service with `shop_id` + PostgreSQL RLS | Accepted |
| [0003](0003-rabbitmq-events-outbox.md) | RabbitMQ domain events with transactional outbox/inbox and CloudEvents | Accepted |
| [0004](0004-money-and-currencies.md) | `Money` in integer minor units; XOF/EUR/USD; fixed EUR–XOF parity | Accepted |
| [0005](0005-rebuild-and-migrate-existing-gnango.md) | Rebuild alongside the existing gnango app, then migrate data | Proposed |
| [0006](0006-keycloak-identity.md) | Keycloak as identity provider with Google brokering; shop roles in account-service | Accepted |
| [0007](0007-api-gateway-versioning-cache.md) | APISIX gateway; URL major versioning; HTTP + Redis caching | Proposed |
| [0008](0008-opentelemetry-everything.md) | All logs, traces and metrics via OpenTelemetry to Grafana | Accepted |
| [0009](0009-campaigns-require-approval.md) | Campaigns are generated automatically but published only after owner approval | Accepted |
| [0010](0010-payment-routing-by-market.md) | Payment methods routed by shop market: SPI in UEMOA (CI, SN, ML, BF, TG), Stripe in Europe and rest of world | Accepted |
| [0011](0011-sales-owns-orders-and-first-payments.md) | sales-service owns orders, customers and receipts, and starts online payments until payment-service exists; stock reserved over events | Accepted |
| [0012](0012-plan-limits-enforced-by-catalog.md) | Catalog enforces the plan's product cap and photo/video storage quota, projected from account events | Accepted |

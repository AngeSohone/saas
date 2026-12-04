# 0001. Microservices per bounded context, Python services, React web, Expo mobile, one monorepo

- **Status:** Accepted
- **Date:** 2026-12-04

## Context

Gnango covers many contexts (catalog, inventory, sales, payments, promotions, marketing, analytics, imports, integrations) with different load and change patterns: imports and analytics are batch-heavy, POS is latency-sensitive, connectors depend on third-party APIs that fail independently. The product owner requires a microservice architecture with RabbitMQ and Keycloak.

## Options considered

1. Modular monolith: simplest to run, but one deploy unit couples releases and failure domains (a stuck Shopify sync or a heavy import affects the POS).
2. **Microservices per bounded context** with async events: independent deploys and scaling, isolated failures; costs more in operations, contracts and testing.

## Decision

- One service per bounded context (12 deployables, see [overview](../architecture/overview.md#services)), database per service, events over RabbitMQ, REST only where a user waits.
- Services in Python 3.13 / FastAPI / SQLModel following the shared Clean Architecture standard; shared code only through versioned libs (`gnango-kernel`, `gnango-messaging`, `gnango-web`, `gnango-testing`), never shared domain models.
- Web in React + TypeScript; mobile in **Expo** (React Native) to share the generated API client and design tokens with web.
- One GitLab **monorepo** with per-service child pipelines and images.
- Allowed consolidation: promotion inside sales, connectors in one deployable, while keeping package and event boundaries.

## Consequences

- Positive: independent scaling (import/analytics workers vs POS), isolated failures, clear ownership.
- Negative: eventual consistency (dashboards lag by seconds), distributed tracing and contract testing are mandatory, more infrastructure (RabbitMQ, Keycloak, gateway, Redis). Mitigated by shared libs, testcontainers and OTel from M0.

# Gnango

Stock and sales management for small shops, on the web, on mobile, and connected to Shopify and social-media shops (Facebook, Instagram, WhatsApp, TikTok).

A shop owner uploads Excel files for providers and products, records supplies and sales, takes payments (Stripe, BCEAO SPI instant payments, cash), handles returns, refunds and cashback, publishes a campaign to their social shops each time new stock arrives, and sees every week what to change to make more profit.

> **Status: planning.** This folder holds the plan. No code has been written yet. Start with [docs/README.md](docs/README.md).

## Clients

| Client | For | Tech |
|---|---|---|
| Web app | owners and admins: back office, dashboards, imports, campaigns | React + TypeScript |
| Mobile app | vendors and owners: point of sale, stock checks, barcode scan, receiving supplies | Expo (React Native) |
| Shopify app | sync of products, stock and orders with the shop's Shopify store | Shopify Admin API + webhooks |
| Social shops | Facebook, Instagram, WhatsApp, TikTok Shop catalogues and posts | channel adapters |

Currencies: **XOF (FCFA), EUR, USD**. Languages: French and English.

Architecture: **microservices** per bounded context (Python/FastAPI), **RabbitMQ** for events, **Keycloak** for identity (Google sign-in), an API gateway for versioning, caching and tracing, and **OpenTelemetry** for logs, traces and metrics into Grafana. See [docs/architecture/overview.md](docs/architecture/overview.md).

Engineering conventions (Clean Architecture, DDD, TDD, Podman, Kubernetes, Terraform, Vault, Harbor, GitLab, Grafana) are those of [personal_projects/docs](../docs/README.md).

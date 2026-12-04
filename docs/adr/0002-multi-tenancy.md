# 0002. Shared databases with `shop_id` and PostgreSQL row-level security

- **Status:** Accepted
- **Date:** 2026-12-04

## Context

Thousands of small shops, each with little data. A leak between shops would be fatal to trust.

## Options considered

1. Database (or schema) per shop: strong isolation, but thousands of DBs × 12 services is unmanageable.
2. **Shared tables with `shop_id`**, enforced in code **and** by PostgreSQL RLS.

## Decision

Option 2. `shop_id` on every tenant row; repositories require a `ShopId`; each transaction sets `app.shop_id` and RLS policies filter all tenant tables; `shop_id` comes from the gateway-resolved membership, never from request bodies; events carry `shop_id`. A cross-tenant contract test runs for every repository.

## Consequences

- Positive: cheap to operate, simple migrations, analytics across shops for admins.
- Negative: a missing `SET LOCAL` fails closed (no rows); noisy-neighbour risk handled with per-shop rate limits and plan limits. Very large shops can later be moved to dedicated DBs without changing the model.

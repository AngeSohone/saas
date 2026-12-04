# 0005. Rebuild alongside the existing gnango app, then migrate

- **Status:** Proposed
- **Date:** 2026-12-04

## Context

The existing gnango repository is a single FastAPI app with its own Google auth, single-price products, decimal money and server-rendered UI. The target is microservices with Keycloak, RabbitMQ, variants, `Money` and multi-channel sales.

## Decision

Don't refactor in place. Build the new services in the new monorepo, use the old app as a functional and UX reference, then migrate data with one-shot jobs and import users into Keycloak, running in parallel for pilot shops before switching. Fix the committed production secrets in the old repo immediately, independently of this decision. See [existing-codebase](../plan/existing-codebase.md).

## Consequences

- Positive: no compromise on the new model; old app keeps running for current users.
- Negative: two codebases for a few months; migration scripts to write and verify. Skipped if the old app has no production data (open question Q16).

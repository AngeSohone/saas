# 0007. APISIX gateway, URL major versioning, layered caching

- **Status:** Proposed (gateway product to confirm, Q18)
- **Date:** 2026-12-04

## Context

The API must support versioning, caching and tracing. Mobile apps lag behind releases. Clients must see one API, not twelve services.

## Decision

- **Apache APISIX** as gateway: JWT validation against Keycloak, forward-auth to account-service, routing per service, `proxy-cache`, rate limiting, OpenTelemetry plugin. Routes declared in `gateway/` and deployed by GitOps.
- **Versioning:** URL major version (`/api/v1`); breaking changes only in a new major version served in parallel; `Deprecation`/`Sunset` headers; ≥ 6 months support; `min_supported_app_version` for forced upgrades; `oasdiff` breaking-change check in CI. Same policy for event versions.
- **Caching:** ETag/conditional requests on all GETs, `Cache-Control` per resource class, gateway proxy-cache for shareable reads, Redis cache-aside in services, event-driven invalidation. Never cache personal data at the gateway.

## Consequences

- Positive: one entry point with consistent security, cheaper mobile traffic (304s), safe evolution of the API for old app versions.
- Negative: gateway config is another artefact to test (route tests in CI); caching needs discipline on keys and invalidation (documented in [api.md](../architecture/api.md#caching)).

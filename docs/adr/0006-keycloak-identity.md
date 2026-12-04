# 0006. Keycloak for identity, Google as brokered IdP, shop roles in account-service

- **Status:** Accepted
- **Date:** 2026-12-04

## Context

Users sign in with Google. There are platform admins and per-shop roles (owner, vendor); a user may belong to several shops. Keycloak is the required identity platform.

## Options considered

1. Shop roles as Keycloak groups/organisations per shop: tokens carry roles, but business rules (≥ 1 owner, plan limits, invitations) would live in Keycloak config and admin API calls.
2. **Keycloak for authentication + platform roles; account-service owns memberships and shop roles**, exposed to the gateway via a cached `/v1/authz`.

## Decision

Option 2. Keycloak realm `gnango`, Google identity provider (only login option for shop users), PKCE clients for web and mobile, client-credentials clients per service, realm role `admin` with OTP/WebAuthn. account-service stores memberships, resolves `X-Shop-Id` → role/permissions for the gateway (Redis-cached, event-invalidated). Realm configuration versioned in `keycloak/`, applied with keycloak-config-cli; secrets in Vault.

## Consequences

- Positive: standard OIDC everywhere, no auth code in services beyond JWT validation, business rules stay in the domain, switching shops needs no new token.
- Negative: one extra (cached) authz hop at the gateway; Keycloak is critical infrastructure (2+ replicas, own DB, monitored).

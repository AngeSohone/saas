# Security, permissions and data protection

## Authentication

- **Keycloak** (realm `gnango`) is the only token issuer. **Google is a brokered identity provider** in Keycloak; local passwords are disabled for shop users. First Google login creates the Keycloak user (first-broker-login flow) and account-service receives `account.user.registered` (via Keycloak event listener → RabbitMQ).
- Web and mobile: authorization code + PKCE. Access token 5 min, refresh token 30 days with rotation and reuse detection (Keycloak "Revoke Refresh Token"). Web keeps tokens in memory with silent refresh through a backend-for-frontend cookie, or `oidc-client-ts` with refresh rotation; mobile stores the refresh token in `expo-secure-store`.
- The active shop is chosen by the client (`X-Shop-Id` header); the gateway verifies membership through account-service before forwarding (see [overview](overview.md#identity-and-access-with-keycloak)).
- Service-to-service: client-credentials tokens per service, with `aud` restricted to the callee; services reject tokens whose audience isn't them.
- `admin` users: Keycloak realm role, Gnango Google Workspace accounts only, **OTP/WebAuthn required** by a Keycloak authentication flow.
- Keycloak config (realm, clients, roles, flows, IdP mapping, without secrets) is versioned in `keycloak/` and applied by `keycloak-config-cli` in CI; secrets (Google client secret, service client secrets) live in Vault.

## Permissions

`O` = own records only (vendor sees their own sales/cash sessions). `—` = denied.

| Capability | admin | owner | vendor |
|---|---|---|---|
| Manage platform, plans, all shops | ✅ | — | — |
| Support session into a shop (audited, visible to owner) | ✅ | — | — |
| Shop settings, members, invitations, integrations | — | ✅ | — |
| Products, categories, providers: create/edit/import | — | ✅ | view (no cost) |
| See cost prices, margins, profit, provider prices | — | ✅ | — |
| Supplies: create / receive | — | ✅ | ✅ |
| Stock adjustments, counts approval | — | ✅ | count only |
| Sell, take payments | — | ✅ | ✅ |
| Discount on sale | — | any | ≤ max set by owner |
| Returns | — | ✅ | ✅ (refund > threshold needs owner) |
| Promotions | — | ✅ | — |
| Campaigns: approve/publish | — | ✅ | draft/share only |
| Newsletter, customer export | — | ✅ | — |
| Dashboards | platform | all | own sales today |
| Cash session | — | all | O |

Implemented as permission names (`catalog.product.write`, `analytics.profit.read`…) mapped to roles in account-service, returned by `/v1/authz` and injected by the gateway. Each service checks permissions in its **application layer** (use cases receive an `Actor{user_id, shop_id, role, permissions}`), not only in routers. Custom roles may come later without code changes.

## Tenant isolation

See [overview: multi-tenancy](overview.md#multi-tenancy): `shop_id` from the token, scoped repositories, PostgreSQL RLS, and cross-tenant contract tests. Object storage keys are prefixed `shops/<shop_id>/…` and served through short-lived pre-signed URLs.

## Payments compliance

- Card data never reaches Gnango (Stripe Checkout/Payment Links/Elements): PCI DSS SAQ A.
- Webhooks: signature verification (Stripe signing secret, SPI participant signature/mTLS as offered, Shopify HMAC), timestamp tolerance, idempotent processing.
- Every money-affecting action (payment, refund, discount above threshold, cashback manual change, price change, stock adjustment) writes an **audit log** entry: who, when, before/after, IP/device.

## Personal data

Customer data (name, phone, email, purchase history) is personal data under the law of each shop's country. Legal review is needed before launch (see open questions):

| Country | Law (to confirm in legal review) | Authority |
|---|---|---|
| Côte d'Ivoire | Law 2013-450 | ARTCI |
| Senegal | Law 2008-12 | CDP |
| Mali | Law 2013-015 | APDP |
| Burkina Faso | Law 001-2021/AN | CIL |
| Togo | Law 2019-014 | IPDCP |
| Europe | GDPR | national DPAs |

Some of these authorities require prior declaration or authorisation of processing, and some restrict transfers of data outside the country. This affects where the databases are hosted (Q15).

| Principle | Implementation |
|---|---|
| Minimisation | Customer record optional at sale; only phone required for cashback |
| Consent | Per channel (email/WhatsApp/SMS), timestamp + source + text shown; no pre-ticked boxes |
| Rights | Owner can export or delete a customer; deletion anonymises sales (keeps amounts for accounting) |
| Retention | Inactive customers anonymised after 3 years (configurable); logs 90 days |
| Processors | Data Processing Agreements with hosting, email, WhatsApp/Meta, Stripe, SPI participant |
| Location | Database in a region acceptable to the shops' regulators (to confirm) |

## Secrets and platform

- All secrets in **Vault**, delivered by External Secrets ([shared docs](../../../docs/deployment/kubernetes.md#secrets-vault--external-secrets)). Per-shop integration tokens (Shopify, Meta, TikTok) are encrypted at rest in the DB with an app-level key from Vault (envelope encryption), never logged.
- **Existing repo issue:** production `.env` files are committed under `infras/kubernetes/overlays/production/secrets/` in the current gnango repository on GitHub. Those credentials must be treated as leaked: rotate them, remove the files, purge history. See [existing-codebase.md](../plan/existing-codebase.md#first-fix-leaked-secrets).

## Application security checklist

- OWASP ASVS L2 as the target; dependency scanning (GitLab + Trivy in Harbor), SAST (ruff security rules / Bandit, Semgrep).
- Rate limiting at the gateway on auth, webhooks, public links (receipts, wallet balance); brute-force detection in Keycloak.
- RabbitMQ: one user per service with permissions limited to its exchanges/queues (vhost `gnango`), TLS, credentials from Vault.
- Internal traffic: NetworkPolicies allow services to be reached only from the gateway and their known callers; mTLS if a service mesh is introduced.
- Upload validation: Excel size/rows/zip-bomb limits, images re-encoded, MIME sniffed.
- CORS restricted to web origins; CSP on the web app.
- Public links (receipt, wallet) use unguessable tokens and expire.

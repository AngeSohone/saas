# The existing `gnango` repository

Location: `Labs/Code/gnango` (GitHub `AngeSohone/gnango`). FastAPI + SQLModel single application, Jinja2 templates, Google auth with `authlib`/`google-auth`, MinIO, Redis, GitHub Actions CI, Kubernetes overlays.

## First fix: leaked secrets

Four production env files are **tracked in git and pushed to GitHub**:

```text
infras/kubernetes/overlays/production/secrets/app.env
infras/kubernetes/overlays/production/secrets/postgresql.env
infras/kubernetes/overlays/production/secrets/redis.env
infras/kubernetes/overlays/production/secrets/minio.env
```

Whatever they contain must be treated as compromised, whether the repository is public or private:

1. **Rotate** every credential in them (database, Redis, MinIO keys, app secret/JWT key, Google OAuth client secret, Sentry DSN if present).
2. Move the values to **Vault** and deliver them with External Secrets ([shared docs](../../../docs/deployment/kubernetes.md#secrets-vault--external-secrets)).
3. `git rm --cached` the files, add `infras/**/secrets/` to `.gitignore`.
4. Purge them from history (`git filter-repo --path infras/kubernetes/overlays/production/secrets --invert-paths`) and force-push. Rotation (step 1) is still required: clones and forks keep the old history.

`.env.test` is also tracked. Check that it contains only test values.

## What exists (commit `ebab57e`)

| Area | Existing | Reuse in the new design |
|---|---|---|
| Accounts / users | `Account` (shop name, country, currency, tax), `User` (role user/admin/customer/vendor), multi-user per account, subscriptions & plans | Concepts → account-service. `Account` = `Shop`; roles remapped: `admin` → Keycloak realm role, `vendor` → shop role `vendor`, account creator → `owner`, `customer` → sales-service `Customer` (not a user) |
| Auth | Google OAuth flow, refresh tokens table | Replaced by Keycloak with Google IdP. Existing users imported into Keycloak (linked by email/Google `sub`) |
| Products / categories | `Product` with single `price`, `discount`, `stock_quantity`, `sku` globally unique | → catalog-service with variants and per-shop SKU uniqueness; `stock_quantity` → inventory-service opening movements; `discount` → promotion-service |
| Suppliers / supplies | `Supplier`, `Supply`, `SupplyItem` with purchase price | → inventory-service `Supply` (+ provider in catalog-service); add reception status & weighted-average cost |
| Sales / orders | `Sale` (paid/returned/refunded), `Order` (pending/processing/shipped/cancelled), items with snapshots | → sales-service; returns/refunds become their own aggregates; payments → payment-service |
| Money | `Decimal` amounts, `Currency` enum `"Euro"/"FCFA"/"US Dollar"`, `tax` default `0.20` | → `Money(amount_minor, ISO code)`; data migration converts values and codes |
| UI | Jinja2 admin panel: dashboard, inventory, sales, supply, payments, newsletter, orders, parameters | Use as **UX reference** for the React web app (screens and fields owners already know) |
| Storage | MinIO dependency | Kept (object storage) |
| Tests | ~21 functional tests (accounts, users, orders, products, webserver) | Rewrite as acceptance tests against the new API; useful as a checklist of expected behaviour |
| CI | GitHub Actions | → GitLab CI ([shared docs](../../../docs/deployment/gitlab-ci.md)) |

## Approach: rebuild alongside, then migrate

The new design (microservices, Keycloak, RabbitMQ, variants, `Money`, multi-channel) changes most models, so the existing code is **not refactored in place** ([ADR-0005](../adr/0005-rebuild-and-migrate-existing-gnango.md)):

1. Freeze features in the existing repo, keep only fixes (and fix the secrets **now**).
2. Build the new services in this monorepo (M0–M3).
3. Write a one-shot **migration job** (M4) per service: read the old PostgreSQL schema, map to new aggregates, publish nothing (bulk load), then rebuild analytics read models.
4. Import users into Keycloak; first Google login links them automatically by verified email.
5. Run both in parallel for pilot shops for one week; compare stock and sales totals daily; then switch DNS and archive the old repo.

If the existing app has no production users, skip steps 3–5 and archive it once M1 is done.

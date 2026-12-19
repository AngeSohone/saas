# Gnango

Stock and sales management for small shops, on the web, on mobile, and connected to Shopify and social-media shops (Facebook, Instagram, WhatsApp, TikTok).

A shop owner uploads Excel files for providers and products, records supplies and sales, takes payments (Stripe, BCEAO SPI instant payments, cash), handles returns, refunds and cashback, publishes a campaign to their social shops each time new stock arrives, and sees every week what to change to make more profit.

> **Status: M0/M1 in progress.** Shared libraries, the account, catalog and inventory services, the web back office and the first mobile screens are built and tested. The plan is in [docs/README.md](docs/README.md).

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

## Web app

`web/` is the back office (React 19, TypeScript, Vite, TanStack Router and Query, Tailwind, react-i18next in French and English). It signs in with Keycloak (code flow + PKCE, tokens in memory only) and calls the services through a typed client generated from their OpenAPI (`packages/api-client`). Design tokens shared with the mobile app are in `packages/ui-tokens`.

Navigation (each entry shows only with the matching permission):

- **Accueil**: dashboard (low stock, recent supplies).
- **Stock** (collapsible, opens on its own pages):
  - *État du stock*: headline tiles (units on hand, units reserved for unpaid orders, number of items, value at cost for owners), a pie of units on hand per category above the list (click a slice or legend row to filter the list, *Afficher tout* to reset; colours stay with their category, past 7 categories the rest fold into *Autres*), levels per location, adjustments.
  - *Produits*: **Importer** (owners): categories, providers and products from an Excel (the downloadable template, one sheet each) or CSV file (`;` or `,`, UTF-8 or Windows-1252, 10 MB, 2 000 rows). Columns are matched by name in French or English (`produit`/`Product Title`, `reference`/`SKU`, `prix_vente`/`Price`…) and can be remapped on screen; the preview shows every row as create / update / skip / error with its line, and the import is all-or-nothing. Importing again updates (match by reference, then barcode, then exact name; rows with the same name are variants). `stock_initial` and `prix_achat` are sent to inventory with the import and become an *Stock initial* movement at that cost in the default location, only for variants that never had a stock movement (so importing again never adds stock twice); the stock appears within a second or two. Otherwise a product has full-text search, variants, prices, barcode, QR code and printable QR label, main provider, stock per location, provenance per provider, **photos** (4 per product; JPEG, PNG or WebP up to 10 MB, re-encoded server-side as JPEG without EXIF/GPS and fitted in 1600 px; the first is the main photo used by social posts and the payment page; drag and drop a photo to first place, or use its star, to change the main photo; the social previews follow within a second), and **its own social post**: the owner publishes the product on Facebook Shop / WhatsApp Business / TikTok Shop from its page, with its payment link, whatever supply it came from (publishing again updates the same listing). A product is published only if it has at least one photo and a price.
  - *Catégories*.
  - *Inventaires* (stock counts): start a count for a location (optionally one category); the expected quantities are frozen at that moment. Vendors type counted quantities (saved as typed, several people can count at once); the owner validates and only the differences are posted, as *Inventaire* movements at average cost. Lines left uncounted do not change; a count can be discarded.
  - *Transferts*: move stock between locations (shop, warehouse…); the average cost moves with the goods. Needs two locations.
  - *Approvisionnements*: create with product search or scan, order, partial or full reception. **Retour fournisseur** (owners): send received items back (damaged, wrong delivery); they leave the stock at their average cost and the supply shows the returned quantities. A received supply shows **Publication sur les réseaux sociaux**: the received products become product posts on Facebook Shop, WhatsApp Business and TikTok Shop, each linking to its Gnango payment page (`/p/{shop}/{product}?v={variant}&c={campaign}`). Drafts are prepared on reception; only the owner publishes (ADR-0009). A product without a photo or a price is flagged and skipped; posts always use the product as it is at publish time. Channels outside the plan, or whose catalog the shop hasn't linked yet, are shown greyed with the reason. **Aperçu** on each product previews its listing on Facebook Shop, WhatsApp Business and TikTok Shop: the content is exactly what is sent (title and description cut to the networks' limits, up to 4 photos, price, payment link); the phone frames are generic mock-ups. In dev every channel is a sandbox: nothing leaves the machine.
  - *Ventes*: every sale with its receipt number, customer, channel and payment method, filterable by channel. **Nouvelle vente** records a sale in the shop (or an order taken by phone/WhatsApp and paid to the shop): products, quantities and negotiated prices, the customer's phone (a known customer is recognised and their social accounts reused), channel, cash or mobile money. Stock goes down and a numbered receipt is ready to open, print or send on WhatsApp.
- **Payment page** (`/p/…` then `/o/…`): after ordering, the customer pays with their **mobile wallet (SPI)** in the UEMOA or **Apple Pay / bank card (Stripe)** elsewhere, or with a **QR code** of the same checkout to scan from the phone that holds the wallet or card; the page updates by itself once the payment is confirmed. In dev the checkout is a sandbox page. **Stripe Connect** is implemented (Checkout Session created on the shop's connected account, confirmation on a signed webhook checked against the payment's session, amount and account); **SPI** is implemented against a *placeholder* participant contract, fully configurable through `SPI_*` settings, to adapt in `sales/infrastructure/spi.py` once the participant's API is known. Neither has run against the real services yet.
- **Commandes**: orders placed from payment links, by status and channel; the detail shows lines, customer (phone, social account), channel, campaign and post, payment attempts and the receipt. An unpaid order can be cancelled (its reservation is released).
- **Paiements**: online payment attempts (SPI, card) and payments taken in the shop, with their status and order.
- **Clients**: the shop's customer book. One customer per phone number, with Facebook, Instagram, WhatsApp and TikTok accounts, notes, number of purchases, total spent and order history. It fills itself from every order and sale; vendors can also add or edit customers. Call and WhatsApp buttons on each customer.
- **Fournisseurs**, **Équipe** (roles, invitation links), **Abonnement** (owners: plan, online renewal, payment history).
- **Boutique** (owners): shop settings; **Recevoir vos paiements** (the SPI merchant id or Stripe account; any change pauses online payments until a Gnango admin checks it); **Réseaux sociaux de la boutique**: the owner signs in with Facebook and with TikTok (OAuth) and picks, among the accounts they administer, the Meta catalogue (Facebook, WhatsApp) and the TikTok shop to link. Nothing is typed and Gnango keeps no user token; the shop shows **Vérifié par connexion** (proved by sign-in) or **Relié par Gnango** (linked by support). The catalogue is shared with Gnango's Business Manager automatically during sign-in (the owner's token is used once, sealed in the short-lived ticket, never stored); if Meta refuses, the owner is told to share it by hand. An id can belong to one Gnango shop only, so no owner can publish into another shop's catalogue. In dev the sign-in is a sandbox with fake accounts. The Meta and TikTok adapters follow the documented APIs but are not yet tested against the real services.

**Online payment is offered only when it can reach the shop.** The payment page takes orders and offers SPI or card only if the plan includes it, the shop's payout account was approved by an admin, and the shop is not suspended or expired. Otherwise it says online payment isn't available and holds no stock. In-shop sales are not affected.

**Customer pages** (no account needed, French or English):

- `/p/{shop}/{product}?v={variant}&c={campaign}&ch={channel}` is the payment link of social posts. The customer picks the model and quantity and gives a name, phone number and social account (required for Facebook, Instagram and TikTok; for WhatsApp the number is used). They then order.
- `/o/{token}`: the stock is reserved for 20 minutes while they pay (SPI in UEMOA, card elsewhere, ADR-0010), then the page confirms. If the item ran out meanwhile it says so and nothing is charged.
- `/r/{token}`: the numbered receipt, with PDF, WhatsApp share and print.

In dev, payments go through a sandbox page where you choose *paid* or *refused*. See ADR-0011.

Lists show 10 rows per page. Errors appear as short notifications without technical references.

**Plans and blocked shops.** Every shop has a plan: Starter (demo), Standard or Business. **Online payment (SPI in the UEMOA, Stripe elsewhere) is open to every plan, Starter included**: the only condition is that the owner enters the payout account and a Gnango admin checks it; plans differ by users, products and social-network features. When the plan expires, or when an admin suspends the shop, members only see a blocked page. Owners get a link to *Abonnement*. A payment (online, or recorded by an admin) extends the period and reopens the shop. The exception is a suspension for "other reason", which only an admin can lift. The API enforces this too: `/authz` refuses `SHOP_SUSPENDED` outside billing.

**Platform admin console** (`/admin`, for Keycloak users with the admin role):

- *Boutiques*: open a shop and invite its owner. The **country** picker (grouped UEMOA / Europe / rest of world) decides the currency, default VAT and payout provider; it shows them before creating. EUR/USD can be chosen where both are allowed.
- Per shop: plan and period, feature overrides, suspend or lift, record a payment, validate the owner's SPI merchant id or Stripe account (online payment opens only then), and **Réseaux sociaux**: the same catalogue / TikTok shop ids, typed by support (this drops the sign-in proof of a changed id); Gnango's platform credentials publish into them.
- *Intégrations*: platform credentials for Stripe, SPI, Meta, WhatsApp and TikTok Shop, encrypted at rest and never returned by the API.

Dev accounts: owner `user-test@example.com` / `gnango-dev`, admin `admin@exemple.com` / `admin-gnandev`.

```bash
make up            # services, Keycloak, Postgres, RabbitMQ
make js-install
make web           # http://localhost:5173  — sign in as user-test@example.com / gnango-dev
make js-test       # typecheck + vitest (web, mobile, api-client)
make api-types     # after an API change: regenerate contracts/openapi and the TS types
```

In dev, Vite stands in for the API gateway: it routes `/api/v1/*` to the service that owns the path, and `/media/*` (public product photos) to catalog (`web/vite.config.ts`), and the client sends the `X-Gnango-Shop-Id` / `X-Gnango-Role` headers the gateway would add.

## Mobile app

`mobile/` is an Expo app (SDK 58, expo-router) for vendors and owners on the shop floor:

- **Products**: search (name, brand, reference, barcode), price, stock per location, provenance per provider.
- **Scan**: barcode or QR code → the product, with the scanned variant first.
- **Receiving**: deliveries waiting to be received; count items with steppers or by scanning them one by one, then confirm (partial or complete). The Idempotency-Key is kept for retries, so a double tap never receives twice.
- **More**: switch shop, plan and included options, where Gnango pays the shop (SPI merchant id or Stripe account, checked by Gnango), language, sign out.
- **Blocked shop**: when the plan has expired or the shop is suspended, the app shows only a screen explaining why. Owners get a *Renouveler mon offre* button that opens the web billing page (`EXPO_PUBLIC_WEB_URL`).
- **Admin** (platform admins, from *More* or the no-shop screen):
  - the shop list, 10 per page, with search;
  - *Ouvrir une boutique*: searchable country picker, then currency, VAT and payout provider; the invitation link is shared with the system share sheet;
  - per shop: suspend (non-payment or other reason, optional note) or lift the suspension. Plan and payments stay on the web console.

Sign-in is Keycloak (code flow + PKCE, client `gnango-mobile`, `offline_access`). The access token stays in memory; the refresh token is kept in the OS keychain (expo-secure-store) and revoked on sign-out. Shops are opened by platform admins, who invite the owner.

```bash
make up && make web    # the web dev server is the mobile app's gateway in dev
make mobile            # then open in Expo Go, or press i / a for a simulator
```

On the iOS simulator `localhost` works. On Android (emulator or USB device) run `adb reverse tcp:5173 tcp:5173` and `adb reverse tcp:8080 tcp:8080` first. Settings are in `mobile/.env.example`.

## Backend

A `uv` workspace (Python 3.13): shared libraries in `libs/python`, one service per bounded context in `services`.

| Package | What it holds |
|---|---|
| `gnango-kernel` | Money in minor units (XOF/EUR/USD), markets (UEMOA / Europe / rest of world) and per-country rules (currency, standard VAT, payout provider), ids (UUIDv7), domain events, roles and permissions |
| `gnango-messaging` | CloudEvents envelope, transactional outbox and relay, inbox dedupe, RabbitMQ or PostgreSQL publisher and consumer (retry, dead letters, trace propagation). `BROKER=rabbitmq` (default) or `BROKER=postgres` with `EVENTS_DATABASE_URL`: a shared `events` database, no RabbitMQ to run |
| `gnango-db` | SQLModel engine, tenant sessions (PostgreSQL row-level security), unit of work, Alembic helpers |
| `gnango-web` | FastAPI app factory: Keycloak JWT, problem+json, `/api/v1` versioning, ETag / If-Match, Redis cache, Idempotency-Key, cursor pagination, OpenTelemetry (traces, metrics, logs over OTLP) |
| `gnango-testing` | pytest plugin: fake Keycloak tokens, Postgres and RabbitMQ testcontainers on Podman, `dev-token` |
| `services/account` | shops, members, invitations, plans and subscriptions (suspension, payments), platform integrations, `/authz` for the gateway |
| `services/catalog` | products, variants, barcodes, categories, providers, product photos (`MediaStore` port: a local volume served at `/media` in dev; an S3 adapter is still to come for production); cost-price projection |
| `services/marketing` | social campaigns: projections of shops (plan features, linked catalogs), products and receptions; a draft campaign per received supply; publishing to Meta catalogs (Graph API `items_batch`) with payment links; sandbox publishers in dev |
| `services/sales` | the customer book per shop (phone in E.164, social accounts), orders from payment links with stock reserved over events, payments (`PaymentGateway` port: sandbox in dev, real SPI/Stripe adapters to come), in-shop sales, numbered receipts (web, PDF); projections of shops, products and availability (ADR-0011) |
| `services/inventory` | locations, stock per variant and location (with the product category, for filters and the per-category breakdown), movements, supplies with partial reception, landed and weighted-average cost, low-stock alerts, stock counts, transfers between locations, returns to providers, reservations (held for unpaid orders: from sales events, `sales.order.placed/paid/cancelled.v1`, or the API; released on expiry), valuation |

Each service has the same layout: `domain` (no frameworks), `application` (use cases and ports), `infrastructure` (SQL, in-memory, migrations), `interfaces` (API, worker, CLI). `make lint` enforces these layers with import-linter.

```sh
make install          # uv sync
make test             # unit + API tests, no containers
make lint             # ruff + architecture contracts
make up               # podman compose: postgres, rabbitmq, redis, 5 services (8001-8005)
make dev-token SHOP=<shop uuid>   # headers to call a service without Keycloak/gateway
make test-integration # needs a running Podman machine
```

Each service is one image (`Containerfile`, `--build-arg SERVICE=...`) that runs `api`, `worker` (outbox relay + consumer) or `migrate`. `catalog republish-products` and `account republish-shops` re-send every product, and every shop and plan, so consumers rebuild their projections. Run them after adding a consumer, e.g. marketing:

```sh
podman exec gnango-account-api-1 gnango-account republish-shops
podman exec gnango-catalog-api-1 gnango-catalog republish-products
podman exec gnango-inventory-api-1 gnango-inventory republish-stock   # e.g. for sales' availability
```

Consumers are idempotent. Settings are listed in each service's `.env.example`. Interactive API docs are served at `http://localhost:800x/docs`.

Without the gateway, the client sends `X-Gnango-Shop-Id` and `X-Gnango-Role` itself (`make dev-token` prints them). In a deployed cluster, APISIX strips those headers and sets them from account-service `/api/v1/authz`.

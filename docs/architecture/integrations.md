# External integrations

Every integration sits behind a **port** in the owning service's `application/ports` and an **adapter** (anti-corruption layer) in its `infrastructure/`. Connectors (Shopify, social) are separate services that translate between external APIs and Gnango events. Each has a fake adapter used in unit tests and in the `dev` environment, so the product works end-to-end before credentials exist.

| Integration | Port | Context | Release | Needs from the business |
|---|---|---|---|---|
| Google sign-in (via Keycloak) | Keycloak identity provider | IAM | R1 | Google Cloud project, one OAuth web client for Keycloak's broker endpoint |
| Stripe (Europe + rest of world) | `PaymentGateway`, `SubscriptionBilling` | payment-service | R1 | Gnango Stripe platform account (Connect) in a supported country |
| BCEAO SPI (CI, SN, ML, BF, TG) | `PaymentGateway`, `SubscriptionBilling` | payment-service | R1 (fake until participant sandbox) | Contract with an SPI participant (bank / e-money issuer) offering an API |
| Shopify | `ShopifyStore` | Catalog, Inventory, Sales | R2 | Shopify Partner account, app listing (custom or public) |
| Facebook / Instagram | `SocialPublisher`, `CommerceCatalog` | Marketing | R1 share, R2 API | Meta Business, app review for publishing permissions |
| WhatsApp | `WhatsAppMessenger`, `CommerceCatalog` | Marketing, Notifications, Sales | R2 | WhatsApp Business Platform (Cloud API) number per shop or via Gnango as tech provider |
| TikTok Shop | `SocialPublisher`, `CommerceCatalog` | Marketing, Sales | R3 | TikTok Shop Partner app; **availability by country to confirm** |
| Email | `EmailSender` | Marketing, Notifications | R1 transactional, R2 newsletter | Provider account (Brevo, Amazon SES, Mailjet…), sending domain with SPF/DKIM/DMARC |
| Copywriting | `CampaignCopywriter` | Marketing | R1 templates, R2 LLM | Optional LLM API key |
| Push | `PushSender` | Notifications | R1 | Expo push credentials (APNs, FCM) |
| Exchange rates | `ExchangeRateSource` | shared | R1 | none (public ECB rates) |

---

## Google sign-in (brokered by Keycloak)

- Google and Yahoo (generic OpenID Connect) are configured as **identity providers in Keycloak** by `scripts/keycloak_sso.py`; the login flow `gnango first broker login` links them to the account with the same e-mail and never creates one. Google: (`kc_idp_hint=google` so users go straight to Google). Redirect URI = Keycloak's broker endpoint; only Keycloak holds the Google client secret (from Vault).
- Web and mobile run OIDC code + PKCE **against Keycloak** (`oidc-client-ts` on web, `expo-auth-session` on mobile). Services only validate Keycloak tokens.
- Mappers import `email`, `email_verified`, name and picture; unverified emails are refused by the first-broker-login flow.
- The existing gnango repo verifies Google tokens itself (`authlib`, `google-auth`, `python-jose`); that code is retired, replaced by Keycloak + JWT validation in `gnango-web`.

## Stripe

- **Scope (decided):** Stripe serves shops in **Europe and the rest of the world** (countries where Stripe is available). It is not offered to UEMOA shops, which use SPI ([ADR-0010](../adr/0010-payment-routing-by-market.md)).
- **Model:** Gnango runs a **Stripe Connect platform**; each Stripe-market shop onboards as a connected account (Express onboarding: Stripe handles KYC, payouts go to the shop's bank). Charges are *direct charges* on the connected account, so the shop is the merchant of record and Gnango can take an optional application fee. The legal entity and country of the Gnango platform account is still open (Q4).
- Currencies: EUR and USD (Stripe also supports XOF as a zero-decimal currency, unused for now).
- Platform subscriptions for Stripe-market shops: Stripe Billing on the platform account.
- In-store card payments: R1 = Payment Links / Checkout QR shown on the POS screen; R3 = Stripe Terminal if hardware is available in the market.
- Webhooks: `checkout.session.completed`, `payment_intent.succeeded|payment_failed`, `charge.refunded`, `invoice.*` (subscriptions). Verified with the signing secret, stored in `inbox`, processed idempotently.
- Refunds: `POST /v1/refunds` with the payment intent; partial refunds supported.
- We never see card data (SAQ A scope).

## BCEAO SPI (Système de Paiement Instantané)

- **Scope (decided):** customer payments and subscription billing for shops in **Côte d'Ivoire, Senegal, Mali, Burkina Faso and Togo**. All five are UEMOA members, so one SPI integration covers them.
- SPI is the BCEAO's interoperable instant-payment system for the UEMOA (XOF only), connecting banks, e-money issuers and microfinance institutions. **Gnango is not a participant.** It integrates through a **participant's API** (a bank or e-money institution offering a merchant/aggregator API on top of SPI).
- What the adapter must support (to be mapped onto the chosen participant's API):
  - create a **payment request** for an amount + reference, returned as an interoperable **QR code** (shown on the POS) and/or sent to the customer's **SPI alias** (phone number);
  - receive the **payment confirmation** (webhook or polling) and map it to `PaymentConfirmed`;
  - initiate a **refund** as a credit transfer back to the payer;
  - reconcile daily from the participant's statement.
- Design the port on these capabilities, not on one provider's API, so the participant can be changed. Build against the `FakeSpiGateway` until a participant sandbox is available.
- Prefer a participant licensed to operate in **all five countries** (a regional bank group or e-money issuer). Otherwise the adapter must route by shop country to several participants, which the port allows.
- Until SPI is certified in production, UEMOA shops take cash and store credit only. Starting partner talks in M0 is on the critical path.
- Open points: participant choice, fees, settlement delay, sandbox access, whether refunds by transfer are allowed under the participant's terms.

## Shopify

- Distributed as a Shopify app (OAuth install, Admin **GraphQL** API, versioned; pin an API version and upgrade quarterly).
- Scopes: `read/write_products`, `read/write_inventory`, `read_orders`, `write_orders` (refunds), `read_locations`.
- Sync rules:

| Data | Source of truth | Direction | Mechanism |
|---|---|---|---|
| Stock quantities | **Gnango** | Gnango → Shopify | `inventorySetQuantities` on `StockChanged` (debounced) |
| Product details (title, description, images, price) | Gnango by default; per-field "Shopify wins" option | both | `productSet` / `products/update` webhook; last-writer-wins with version check, conflicts listed for the owner |
| Orders | Shopify | Shopify → Gnango | `orders/create`, `orders/paid`, `orders/cancelled` webhooks → `Order` with channel `shopify` |
| Refunds | whichever side initiates | both | `refundCreate` / `refunds/create` webhook |

- Mapping table `shopify_link(shop_id, entity, gnango_id, shopify_gid)`; initial import of an existing Shopify catalogue matches by SKU/barcode.
- Mandatory privacy webhooks (`customers/data_request`, `customers/redact`, `shop/redact`) implemented.

## Meta: Facebook, Instagram, WhatsApp

- **R1, no API:** campaign "share" mode: generated text + images downloaded or passed to the phone's share sheet. Works for every shop from day one.
- **R2, API publishing:** shop connects its Facebook Page (and linked Instagram professional account) via Facebook Login for Business.
  - Facebook Page posts: Pages API (`/{page-id}/photos`, `/feed`).
  - Instagram: Content Publishing API (container → publish; carousel for several products). Requires a professional account linked to the Page.
  - Requires Meta **app review** for publishing permissions; plan 2–6 weeks.
- **Catalogue:** products synced to a Meta Commerce catalogue (Catalog Batch API) so Facebook/Instagram shops and WhatsApp catalogue show live prices and stock.
- **WhatsApp Business Platform (Cloud API):**
  - Business-initiated messages (newsletters, campaign broadcasts, receipts) need **pre-approved message templates** and customer **opt-in**; marketing conversations are charged per message by Meta.
  - Click-to-chat links (`wa.me/<number>?text=<campaign code>`) attribute incoming WhatsApp orders to a campaign without the API (works in R1).
  - WhatsApp **Status** posts can't be published via the API. Share mode only.
- Attribution: each post carries a campaign code / UTM; orders created from WhatsApp chats get the code picked by the vendor or parsed from the first message.

## TikTok Shop

- Product listing and order sync through the TikTok Shop Partner API (seller authorisation, product create/update, inventory update, order webhooks).
- **TikTok Shop is open to sellers only in some countries.** Check availability for each target market before committing (see open questions). Fallback: TikTok content is supported in share mode (video/image + caption + link), and sales are recorded with channel `tiktok` manually or via link attribution.

## Email (transactional + newsletter)

- Port `EmailSender.send(message)` + `bulk_send(batch)`. Adapter for one provider chosen at R1 (Brevo or Amazon SES suggested: EU data location, good deliverability, low cost).
- Sending domain per environment with SPF, DKIM, DMARC; per-shop "From name", reply-to = shop email.
- List-Unsubscribe header + one-click unsubscribe; bounces/complaints via webhook → consent revoked.

## Campaign copywriting

- R1: deterministic templates per channel and language (FR/EN), filled with product name, price, promotion, shop name, hashtags from category.
- R2: optional LLM adapter (`CampaignCopywriter` port) producing 2–3 variants per channel from structured product data. Owner always reviews. The prompt never includes customer personal data. Falls back to templates on error/timeout.

## Excel import

- Read: `python-calamine` (xlsx/xls), stdlib `csv` with encoding/delimiter sniffing; files stored in object storage, processed by a worker.
- Header synonyms dictionary (FR/EN) per entity; fuzzy match (normalised, accent-insensitive); saved per shop so the next import maps automatically.
- Row validation reuses domain value objects (`Money`, `Sku`, `PhoneNumber`), so import rules are exactly the business rules.
- Templates (`excel-templates/*.xlsx`) are generated in CI from the same field definitions, with data validation lists (categories, units, currencies).

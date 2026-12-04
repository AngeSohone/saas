# Open questions

Each needs an answer from the business side (owner: TBD) before the milestone shown. Answers are recorded here and, when structural, as an ADR.

| # | Question | Why it matters | Needed by | Proposed default |
|---|---|---|---|---|
| Q1 | Does **admin** mean Gnango platform staff, or a shop-level manager above vendors? | Permission model | M0 | Platform staff; add a shop `manager` role later if needed |
| Q2 | ~~Target countries~~ **Answered 2026-12-04:** Côte d'Ivoire, Senegal, Mali, Burkina Faso, Togo (SPI); Europe and rest of the world (Stripe) | n/a | n/a | [ADR-0010](../adr/0010-payment-routing-by-market.md) |
| Q3 | Which **SPI participant** (bank / e-money issuer) will provide API access in **CI, SN, ML, BF and TG**, and is a sandbox available? | SPI is the main payment method of the launch market; contract and certification are on the critical path | **M2** (start talks in M0) | Shortlist 2 regional participants in M0 |
| Q4 | ~~Stripe scope~~ **Answered:** Stripe for Europe and rest of world. **Still open:** which Gnango legal entity/country holds the Stripe Connect platform account? | Stripe platform onboarding, contracts, taxes | M2 | Entity in an EU country |
| Q5 | Is **mobile money** (Wave, Orange Money, MTN MoMo) required before SPI is live? | Most counter payments in the region are mobile money today | M2 | Add an aggregator adapter (e.g. PayDunya, CinetPay) behind the same port if pilots ask |
| Q6 | "tiptop shops" = **TikTok Shop**? Is TikTok Shop available for sellers in the target countries? | If not, TikTok is share-mode only | M6 | Share-mode TikTok in R1; API only where available |
| Q7 | Online shop: is **Shopify** *the* online shop, or do shops also need a Gnango-hosted mini storefront? | Large scope difference | M3 | Shopify only; revisit after pilots |
| Q8 | Shopify app: **public** (App Store listing, review) or **custom** per merchant? | Review time, distribution | M6 | Public app, unlisted at first |
| Q9 | WhatsApp: one Gnango WhatsApp Business number, or each shop's own number via Gnango as Meta **tech provider**? | Onboarding, costs, brand | M6 | Each shop's own number (embedded signup) |
| Q10 | Who pays channel costs (WhatsApp marketing messages, SMS, LLM)? Included in plans or billed per use? | Pricing | M5 | Quota per plan + top-up |
| Q11 | Subscription plans and prices per currency? | SUB-01 limits | M4 | Free / Pro / Business; see existing `subscription_plans` |
| Q12 | UI languages: French + English enough? Wolof or other local languages? | i18n scope, campaign copy | M3 | FR + EN; copy templates ready for more |
| Q13 | Tax: prices shown tax-included? Reduced rates per product (VAT is 18 % standard in CI, SN, ML, BF, TG; EU rates vary)? | Totals, receipts | M2 | Prices tax-included, tax rate per shop with per-product override |
| Q14 | Receipts: are fiscal/normalised invoices required in CI, SN, ML, BF or TG (e.g. certified invoicing / electronic invoicing systems)? | Legal compliance; may need a per-country fiscal adapter | M2 | Research the five countries in M0 |
| Q15 | Data hosting location and legal review (ARTCI, CDP, APDP, CIL, IPDCP declarations; GDPR for European shops). Is hosting outside the five countries allowed? | Compliance, hosting choice, possibly per-region clusters | M0 (hosting) / M4 (declarations) | Legal review in M0 |
| Q16 | Does the existing gnango app have production users/data to migrate? | Migration effort | M4 | See [existing-codebase](existing-codebase.md) |
| Q17 | Hosting: which Kubernetes cluster, and are Keycloak / RabbitMQ / Grafana shared platform services or dedicated to Gnango? | Terraform scope, cost | M0 | Dedicated namespaces on the shared cluster; shared Grafana and Vault, dedicated Keycloak realm and RabbitMQ vhost |
| Q18 | API gateway: APISIX (proposed) acceptable, or is there an existing company gateway (Kong, Traefik, NGINX)? | Platform consistency | M0 | APISIX |
| Q19 | Can a **UEMOA shop accept card payments from foreign customers** (diaspora buying online)? Stripe can't pay out to UEMOA shops | Online sales to Europe | M6 | Not in R1; revisit with the SPI participant (international card acquiring) or a regional PSP |

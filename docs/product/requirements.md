# Functional requirements

Format: **ID**: *As a <role>, I want <capability> so that <benefit>.* Then the acceptance criteria (AC). Release tag in brackets.
IDs are referenced from tests (`test_..._REQ_SUP_03`), commits and the roadmap.

Roles: `admin` (Gnango staff), `owner` (shop owner), `vendor` (shop staff). See the [permission matrix](../architecture/security.md#permissions).

---

## IAM: users, shops, roles

**IAM-01** [R1] *As anyone, I want to sign in with my Google account so that I have no password to remember.*
- Google OpenID Connect (authorization code + PKCE on web and mobile). Only verified Google emails are accepted.
- First sign-in without an invitation creates a **shop** and makes the user its `owner` (onboarding wizard starts).
- Session: short-lived access token (15 min) + rotating refresh token (30 days, revocable).

**IAM-02** [R1] *As an owner, I want to invite vendors by email so that my staff can sell without seeing my profits.*
- Invitation link valid 7 days; accepting it with the matching Google account joins the shop as `vendor`.
- Owner can deactivate a vendor at once; their sessions are revoked.

**IAM-03** [R1] *As an owner, I want to transfer or share ownership so that the shop survives if I change phone or partner.*
- A shop has ≥ 1 owner at all times (invariant).

**IAM-04** [R1] *As an admin, I want to list, suspend and support shops so that the platform stays healthy.*
- Admin can view a shop's data **only** through an audited "support session" the owner can see.

**IAM-05** [R1] *As an owner, I want to set my shop profile (name, logo, country, base currency, tax rate, receipt footer, languages).*
- The country determines the market (UEMOA / Europe / rest of world), default currency (XOF for UEMOA), default VAT (the country's standard rate, e.g. 18 % in CI, SN, ML, BF, TG, BJ; 19 % in NE, GW; table `STANDARD_VAT` in `gnango_kernel.markets`), payment methods and data-protection texts. Changing country after the first sale requires support (admin).

---

## CAT: products, categories, providers

**CAT-01** [R1] *As an owner, I want to create and edit products* (name, category, brand, SKU, barcode, unit, sale price, cost price, tax, images, variants such as size/colour, min stock level, active flag).
- SKU unique per shop; generated if blank. Barcode/QR can be printed (label sheet PDF).

**CAT-02** [R1] *As an owner, I want to upload an Excel file of products so that I don't type my catalogue.* See [Excel import](#imp-excel-import).

**CAT-03** [R1] *As an owner, I want to manage categories* (two levels: category > sub-category).

**CAT-04** [R1] *As an owner, I want to manage providers* (name, contact person, phone/WhatsApp, email, address, payment terms, products supplied, default lead time) and import them from Excel.

**CAT-05** [R1] *As an owner, I want prices in XOF, EUR or USD* with one **base currency** per shop; optional price overrides per currency for channels that sell abroad.

---

## IMP: Excel import

**IMP-01** [R1] *As an owner, I want to download ready-made Excel templates* (products, providers, initial stock, customers) with an example row, a notes sheet and drop-down lists.

**IMP-02** [R1] *As an owner, I want to upload any reasonable Excel/CSV file*, not just the template.
- Column auto-mapping by header synonyms (FR/EN: *Prix de vente*, *PV*, *Price*…), with a manual mapping screen to fix it.
- **Preview** before commit: rows to create / update / skip, with each error on its row and cell ("Prix vide ligne 14").
- Matching on SKU, then barcode, then exact name, so re-importing updates instead of duplicating.
- Import is all-or-nothing per file, runs in background for > 1 000 rows, notifies when done.
- Up to 50 000 rows / 10 MB. `.xlsx`, `.xls`, `.csv` (`;` or `,`, UTF-8 or Windows-1252).

**IMP-03** [R1] *As an owner, I want to export any list to Excel* (products, stock, sales, customers).

---

## SUP: supplies (receiving stock)

**SUP-01** [R1] *As an owner or vendor, I want to record a supply from a provider* (date, provider, lines: product, quantity, unit cost, optional expiry/lot; delivery fees; discount; currency).
- Products not yet in the catalogue can be created inline from the supply.
- Supply can be created from an Excel/CSV **delivery note** or from a photo (R3, OCR).

**SUP-02** [R1] *When a supply is **received**, stock increases and the cost price is updated* using weighted-average cost (fees allocated pro rata to line value).
- Status flow: `draft → ordered → received` (partial reception allowed) or `cancelled`. A received line can't be edited, only corrected by a counter-movement.

**SUP-03** [R1→R2] *When a supply is received, Gnango proposes a campaign* for the new or restocked products (see CMP).

**SUP-04** [R2] *As an owner, I want to track what I owe each provider* (paid / partially paid / due date).

---

## INV: inventory

**INV-01** [R1] Stock per product (and variant) per **location** (shop, warehouse; one location by default).
**INV-02** [R1] Every change is a **stock movement** with a reason: `supply`, `sale`, `return`, `adjustment`, `loss`, `transfer`, `count`. No direct edits of quantity.
**INV-03** [R1] *As an owner, I want low-stock alerts* (below min level) by in-app notification, push and daily email.
**INV-04** [R1] *As an owner, I want to do a stock count* (full or partial, by scanning on mobile); differences are posted as `count` movements after approval.
**INV-05** [R1] Stock valuation at cost (total and by category).
**INV-06** [R2] Stock reserved by open online orders (Shopify, WhatsApp) is shown as *reserved*, not *available*.

---

## SAL: sales and orders

**SAL-01** [R1] *As a vendor, I want to sell at the counter in a few taps*: search/scan products, quantities, apply promotion, choose customer (optional), payment method(s), print/share receipt (WhatsApp, SMS, email, thermal printer).
**SAL-02** [R1] Each sale records its **channel**: `store`, `shopify`, `facebook`, `instagram`, `whatsapp`, `tiktok`, `other_online`. Online channels are set automatically by integrations; the vendor picks it for manual social sales (e.g. a WhatsApp order).
**SAL-03** [R1] Split payment (e.g. part cash, part SPI). Sale is `paid` when payments ≥ total.
**SAL-04** [R1] Sales can't make stock negative unless the owner enables "allow negative stock" (then flagged for review).
**SAL-05** [R2] Orders from Shopify and social shops arrive as **orders** (`pending → confirmed → paid → delivered`, or `cancelled`) and become sales when paid.
**SAL-06** [R1] Offline POS on mobile: sales stored locally, synced with idempotency keys; conflicts (stock) reported, never lost.
**SAL-07** [R1] Customer record (name, phone, email, consent flags) captured optionally at sale; phone number is the main key.

---

## PAY: payments

**PAY-01** [R1] Methods available **by shop country** ([ADR-0010](../adr/0010-payment-routing-by-market.md)):
- UEMOA shops (CI, SN, ML, BF, TG): **BCEAO SPI** (dynamic QR on screen / payment request to customer alias), cash, store credit; mobile money via aggregator [R3, optional].
- Europe and rest-of-world shops: **Stripe** (card/wallets via Payment Link or QR on screen; Terminal R3), cash, store credit.
- The POS shows only the methods of the shop's market; the owner can't enable Stripe for a UEMOA shop or SPI for a non-UEMOA shop.
**PAY-02** [R1] A payment is confirmed only on provider confirmation (webhook), never on client redirect.
**PAY-03** [R1] Payments are in the sale's currency. EUR↔XOF uses the fixed parity 1 EUR = 655.957 XOF; USD uses a daily rate stored with each conversion.
**PAY-04** [R1] Daily cash-up: expected vs counted cash per vendor/register.

---

## RET: returns, refunds, cashback

**RET-01** [R1] *As a vendor, I want to register a return* of some or all lines of a sale (within the shop's return window, default 7 days), with a reason and the item condition (`resellable` → back to stock, `damaged` → `loss` movement).
**RET-02** [R1] A return leads to a **refund** to the original method (Stripe refund API, SPI return transfer, cash) **or** to **store credit**. Refund total ≤ paid amount minus already-refunded amount (invariant).
**RET-03** [R1] Refunds above a threshold need owner approval.
**RET-04** [R2] **Cashback**: the owner sets a rate (e.g. 2 %) per shop or category; on each paid sale linked to a customer, cashback is credited to the customer's wallet after the return window ends; usable as a payment method; expiry configurable. Returns reverse the cashback.
**RET-05** [R2] Customer can see their wallet balance on their receipts and via a link.

---

## PRM: promotions and discounts

**PRM-01** [R1] Discount on a sale line or whole sale (% or amount), by vendor within a max set by owner.
**PRM-02** [R1] Promotions: period, target (products, categories, all), type (%, fixed amount, fixed price), channels where valid, optional promo code, usage limit.
**PRM-03** [R3] Rules: buy X get Y, bundles, nth item, tiered by quantity, customer segment.
**PRM-04** [R1] Margin guard: warn when a promotion sells below cost price.
**PRM-05** [R2] Promotion performance: incremental sales and margin vs the previous period (feeds the profit analysis).

---

## CMP: campaigns at each supply

**CMP-01** [R1] When a supply is received, Gnango generates a **campaign draft** for each connected channel (Facebook page, Instagram, WhatsApp status/broadcast/catalog, TikTok Shop), containing:
- the new/restocked products, images, prices (and active promotion);
- text adapted per channel (length, hashtags, emojis), in the shop's language;
- a tracked link or WhatsApp click-to-chat link with a campaign code, for attribution.

**CMP-02** [R1] Owner reviews, edits, picks channels and schedule, then **approves**. Nothing is published without approval (owner can enable auto-publish per channel, R2).
**CMP-03** [R1] Without API connection, the owner can **share manually** (download images + copy text, native share sheet on mobile).
**CMP-04** [R2] Auto-publish through the channel APIs; product catalogue sync to Meta Commerce and TikTok Shop.
**CMP-05** [R2] Campaign results: reach/engagement where the API gives it, clicks, orders and sales attributed (campaign code/UTM/channel), revenue and margin.

---

## NEW: newsletter

**NEW-01** [R2] *As an owner, I want to send a newsletter to my best customers* (e.g. new arrivals, promotions).
- Segments: best customers (top RFM score), by category bought, lapsed customers, all opted-in.
- Only customers with **marketing consent** for that channel; unsubscribe link in every message.
- Email first (template editor with product blocks); WhatsApp broadcast with approved templates (R3).
- Can reuse a campaign's content in one click.
- Results: delivered, opened, clicked, sales attributed in the following 7 days.

---

## DSH: dashboards and analysis

Full metric definitions in [analytics/dashboards.md](../analytics/dashboards.md).

**DSH-01** [R1] Home dashboard: today's sales, profit, number of sales, low-stock items, pending orders, cash in drawer.
**DSH-02** [R1/R2] **Sales per channel**: store, online (Shopify), and each social shop (Facebook, Instagram, WhatsApp, TikTok): revenue, orders, average basket, margin, trend; filter by period, vendor, category.
**DSH-03** [R1] **Customers per product category**: unique customers, new vs returning, revenue per customer, top customers per category.
**DSH-04** [R1 weekly / R2 monthly] **Profit optimisation analysis**: margin by product/category/channel, ABC analysis, slow movers and dead stock, reorder suggestions, promotion ROI, price suggestions; sent as a weekly and monthly report with 3–5 concrete recommendations.
**DSH-05** [R1] Every dashboard exportable to Excel/PDF; amounts shown in the shop's base currency.
**DSH-06** [R1] Admin dashboard: active shops, sales volume, subscriptions, errors per integration.

---

## SHP: Shopify

**SHP-01** [R2] Connect a Shopify store (OAuth, Shopify app).
**SHP-02** [R2] Product and stock sync: Gnango is the **source of truth for stock**; product details sync both ways with conflict rules (see [integrations](../architecture/integrations.md#shopify)).
**SHP-03** [R2] Shopify orders imported in near real time (webhooks), with stock reserved and channel `shopify`.
**SHP-04** [R2] Refunds made in Gnango for Shopify orders are pushed to Shopify, and the other way round.

---

## SUB: subscriptions (platform billing)

**SUB-01** [R1] Plans (e.g. Free: 1 vendor, 200 products; Pro; Business) priced per market: XOF billed via SPI (UEMOA shops), EUR/USD billed via Stripe Billing (Europe / rest of world). Limits are enforced softly (warning, then read-only after grace period).

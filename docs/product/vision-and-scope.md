# Vision and scope

## Problem

Small shops (boutiques, cosmetics, clothing, electronics, food retail) sell at the same time in store, on WhatsApp, on Facebook/Instagram, sometimes on TikTok and on an online store. Stock is tracked in notebooks or Excel, so:

- they sell products they no longer have, or forget products they do have;
- they don't know which channel actually brings sales;
- every new delivery has to be announced by hand on each social network;
- they don't know their real margin per product, so promotions are guesses;
- they have no list of their best customers to bring them back.

## Vision

> *Anyone with a shop and an Excel file is running Gnango within 15 minutes, and from then on knows each week what to buy, what to promote and who to contact.*

## Markets

| Market | Countries | Shop currency | Customer payments | Platform subscription |
|---|---|---|---|---|
| **UEMOA** (launch) | Côte d'Ivoire 🇨🇮, Senegal 🇸🇳, Mali 🇲🇱, Burkina Faso 🇧🇫, Togo 🇹🇬 | XOF | **BCEAO SPI** (QR / alias), cash, store credit | SPI |
| **Europe** | EU/EEA, UK, Switzerland | EUR (or USD) | **Stripe** (card, wallets, payment links), cash, store credit | Stripe Billing |
| **Rest of the world** | countries where Stripe is available | USD (or EUR) | **Stripe**, cash, store credit | Stripe Billing |

The payment method offered depends on **the shop's country** ([ADR-0010](../adr/0010-payment-routing-by-market.md)). All five UEMOA launch countries are on UTC+0, use French as the business language and have a standard VAT rate of 18 %.

## Users (personas)

| Persona | Role in Gnango | Typical device | Needs |
|---|---|---|---|
| **Awa**, shop owner | `owner` | phone first, laptop sometimes | Import her catalogue from Excel, see sales and profit, launch campaigns, decide promotions |
| **Moussa**, sales clerk | `vendor` | phone / tablet at the counter | Sell fast (scan, cash, SPI QR, card), check stock, take a return |
| **Gnango team** | `admin` | laptop | Onboard shops, manage subscriptions, support, monitor the platform |
| **Customer** | not a user (no login in v1) | n/a | Pays, receives receipts, newsletters, cashback |

## Goals and success measures

| Goal | Measure (6 months after launch) |
|---|---|
| Easy onboarding | 80 % of new shops import products via Excel in the first session; median time-to-first-sale < 15 min |
| Reliable stock | stock discrepancies found at inventory count < 2 % of units |
| Channel insight | ≥ 90 % of sales have a known channel |
| Campaign automation | ≥ 70 % of supplies produce at least one published campaign |
| Profit | active shops open the weekly profit report ≥ 3 times/month |

## Release scope

| Capability | R1 MVP | R2 Channels | R3 Growth |
|---|---|---|---|
| Google sign-in, shops, roles admin/owner/vendor, invitations | ✅ | | |
| Products, categories, providers: CRUD + **Excel import/export** | ✅ | | |
| Supplies (receiving stock), inventory, stock movements, counts | ✅ | | |
| Sales at the counter (web + mobile POS), receipts | ✅ | | |
| Payments: cash + **BCEAO SPI** for UEMOA shops (QR / alias) | ✅ (production as soon as the SPI participant certifies us) | | |
| Payments: cash + **Stripe** for Europe / rest-of-world shops (card/link) | ✅ | | |
| Returns, refunds, **cashback wallet** | ✅ returns/refunds | ✅ cashback | |
| Promotions and discounts | ✅ simple (% / amount, period) | | ✅ rules (bundles, buy X get Y) |
| Sales dashboard per channel, customers per category | ✅ | ✅ per social shop | |
| **Shopify** sync (products, stock, orders) | | ✅ | |
| **Campaign generation at each supply** | ✅ drafts + share links | ✅ auto-publish FB / IG / WhatsApp | ✅ TikTok Shop |
| Weekly / monthly **profit analysis** | ✅ weekly report | ✅ monthly + recommendations | ✅ forecasting |
| **Newsletter** to best customers | | ✅ email | ✅ WhatsApp broadcast |
| Mobile app (Expo) | ✅ POS + stock + receiving | ✅ campaigns | |
| Multi-currency XOF / EUR / USD | ✅ | | |
| Multi-shop owner (several boutiques) | | | ✅ |

## Out of scope (for now)

- Accounting (general ledger, VAT returns). We export CSV for the accountant.
- Delivery/logistics management beyond a "delivered" status.
- Gnango-hosted online storefront: the online shop is Shopify (see [open questions](../plan/open-questions.md)).
- Customer accounts and login.
- Payroll and staff scheduling.

## Non-functional requirements

| Area | Requirement |
|---|---|
| Usability | Usable by someone who has never used business software. Every main task in ≤ 3 taps from home. French by default. See [ux-principles.md](ux-principles.md) |
| Connectivity | Mobile POS keeps selling offline and syncs later (unstable 3G/4G) |
| Performance | API p95 < 300 ms; dashboard load < 2 s for 2 years of data on a 10k-product shop |
| Availability | 99.5 % monthly for API; payments and POS degrade gracefully (cash always possible) |
| Data | Multi-tenant; a shop never sees another shop's data; daily backups, 30-day retention, tested restore |
| Security | Google sign-in only; no card data stored (Stripe handles it); audit log of money-affecting actions |
| Privacy | Customer consent for marketing; unsubscribe in one click; data export/deletion on request (data-protection laws of CI, SN, ML, BF, TG; GDPR for European shops) |
| Money | Exact arithmetic (integer minor units); XOF has no decimals |

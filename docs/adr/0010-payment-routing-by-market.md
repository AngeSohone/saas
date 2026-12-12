# 0010. Route payment methods by the shop's market: SPI in UEMOA, Stripe elsewhere

- **Status:** Accepted
- **Date:** 2026-12-04

## Context

Gnango launches in Côte d'Ivoire, Senegal, Mali, Burkina Faso and Togo, all UEMOA members that use XOF and BCEAO's SPI. It also serves shops in Europe and the rest of the world. Stripe doesn't onboard businesses in these UEMOA countries; SPI only handles XOF within the UEMOA.

## Decision

- Each shop belongs to a **market**, derived from its country: `uemoa` (the eight WAEMU members: BJ, BF, CI, GW, ML, NE, SN, TG — launch focus CI, SN, ML, BF, TG), `europe`, `rest_of_world`.
- `uemoa` shops: **SPI** (via a participant's API) + cash + store credit, in XOF; subscriptions billed in XOF via SPI.
- `europe` / `rest_of_world` shops: **Stripe** (Gnango Connect platform, shop = connected account, direct charges) + cash + store credit, in EUR/USD; subscriptions via Stripe Billing.
- payment-service selects the `PaymentGateway` adapter from the shop's market (`PaymentGatewayRouter`). Use cases never name a provider.
- Adding another market (other UEMOA countries, mobile-money aggregator, another PSP) means a new adapter and a routing rule, not a domain change.

## Consequences

- Positive: each shop sees only methods that work where it is; one SPI integration covers all five launch countries; Stripe handles KYC/payouts for non-UEMOA shops.
- Negative: SPI becomes critical for the launch market, so the participant contract is on the critical path (moved from R2 to R1). UEMOA shops can't take foreign card payments yet (open question Q19). A shop changing country needs support.

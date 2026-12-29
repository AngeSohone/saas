# 0011. Sales owns orders, customers and receipts, and starts online payments until payment-service exists; stock is reserved over events

- **Status:** Accepted
- **Date:** 2026-12-06

## Context

Every sale must carry a numbered receipt and be linked to its order, the channel where the product was ordered (shop, Facebook, Instagram, WhatsApp, TikTok, website), and the customer's phone number and social account. Each shop keeps its own customer book. Customers order from the payment links that marketing publishes (`/p/{shop}/{product}?v={variant}&c={campaign}`) and pay online (ADR-0010). Vendors also sell in the shop, for cash or mobile money.

The target design (ADR-0001) puts payments in a separate payment-service, but that service does not exist yet. The real SPI and Stripe Connect adapters are not written either. Services also have no service-to-service authentication: they only talk through RabbitMQ events (ADR-0003).

## Decision

- **sales-service** owns:
  - the customer book: one customer per shop per phone number, stored in E.164 using the shop's country, plus social accounts and notes;
  - orders (`C-000001`, numbered per shop) and their payment attempts;
  - sales and receipts (`2026-000001`, numbered per shop per year).
  
  Numbers come from an atomic counter table, so there are no gaps from races.
- **Public pages need no account.** The storefront, the order, payment and the receipt are reached by a product id or an unguessable token (`secrets.token_urlsafe(18)`, about 144 bits). These pages show the phone number masked and never show the social account. Placing an order needs an `Idempotency-Key`. An order is capped at 20 units, and the customer has 20 minutes to pay.
- **Stock is reserved by events, not by calls.**
  1. sales publishes `sales.order.placed.v1`.
  2. inventory reserves all lines or none, then answers `inventory.reservation.held.v1` or `inventory.reservation.refused.v1`. The reservation reference is the order id.
  3. When the order is paid, `sales.order.paid.v1` makes inventory confirm the reservation as a SALE movement (`order:{number}`).
  4. On cancellation or expiry, `sales.order.cancelled.v1` releases the reservation. When inventory expires a hold on its own (a provider payment still pending), it publishes `inventory.reservation.expired.v1` and sales stores `hold_ended_at` on the order.
  
  An in-shop sale is placed and paid in one step.
- **The stock never goes below zero.** The database enforces `on_hand >= 0`.
  - An in-shop sale larger than the available stock is refused with 422 `INSUFFICIENT_STOCK`. The details list each short article with what was asked and what is available. Nothing is recorded.
  - An order paid after its hold ended is a sale only if the units are still free. Otherwise the payment stays confirmed but no sale is recorded: the order becomes `out_of_stock` (`closed_reason` `paid_out_of_stock`, with the shortages) and `sales.order.out-of-stock.v1` is published, so the owner can refund.
  - If two sales still cross, inventory takes only what is there and stops at zero. The movement carries a note ("N missing") and a warning is logged.
- **Sales reads the data it needs from projections.** It keeps its own copy of shops (country, market, currency), products and variants (prices) and availability, rebuilt from `account.shop.*`, `catalog.product.*` and `inventory.stock.changed.v1`. It never calls those services.
- **Online payments start in sales, behind a `PaymentGateway` port.** Methods are chosen by market, as ADR-0010 requires.
  - In dev, a sandbox gateway lets the tester pick the outcome; it is refused outside dev.
  - Without a gateway, online payment is reported as unavailable.
  - The pending payment and its confirmation are stored in sales.
  
  When payment-service arrives, it will take over the gateway and the webhooks, and send `payment.confirmed` events. Sales will then consume those events in place of its port. The order, sale and receipt model does not change.
- The worker expires overdue orders every minute. An order with a payment still pending is not expired, so a late SPI confirmation cannot hit an order whose stock was already released.

## Consequences

- Positive:
  - A customer can order and pay from a social post without an account.
  - Stock can't be sold twice while someone is paying.
  - Every sale, online or in the shop, ends with a shareable receipt (web page, PDF, WhatsApp) tied to its customer, channel and campaign.
- Negative:
  - Payments live in sales until payment-service exists, so the gateway code will move later. The events and the public API stay the same.
  - Availability shown on the storefront is a projection and can lag by about a second. Inventory still decides: an order on stock that has just run out ends as "Rupture" with nothing charged.
  - Public endpoints need rate limiting at the gateway (APISIX `limit-req` on `/api/v1/public/*`) before production.

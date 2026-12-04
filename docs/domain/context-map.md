# Context map

Each bounded context is a **microservice** with its own database ([service list](../architecture/overview.md#services)). Contexts talk through **domain events on RabbitMQ** and, only where a user waits for an answer, through REST via service-to-service calls.

```mermaid
flowchart TB
  subgraph Core
    CAT[Catalog<br/>products · variants · categories · providers · prices]
    INV[Inventory<br/>locations · stock movements · counts · supplies]
    SAL[Sales<br/>orders · sales · returns · customers]
    PAY[Payments<br/>payments · refunds · wallets/cashback]
    PRM[Pricing & Promotions<br/>promotions · discounts · promo codes]
  end
  subgraph Supporting
    MKT[Marketing<br/>campaigns · channel posts · newsletters · segments · consent]
    ANA[Analytics<br/>read models · dashboards · profit reports]
    IMP[Import/Export<br/>Excel/CSV mapping, preview, jobs]
  end
  subgraph Generic
    IAM[Identity & Access<br/>users · shops · members · roles · subscriptions]
    NOT[Notifications<br/>push · email · WhatsApp · SMS]
  end
  subgraph External
    GOO[(Google OIDC)]
    STR[(Stripe)]
    SPI[(BCEAO SPI via participant)]
    SHO[(Shopify)]
    META[(Meta: Facebook · Instagram · WhatsApp)]
    TT[(TikTok Shop)]
    ESP[(Email provider)]
  end

  IMP -- commands --> CAT
  IMP -- commands --> INV
  INV -- SupplyReceived --> MKT
  INV -- SupplyReceived --> CAT
  SAL -- SaleCompleted --> INV
  SAL -- SaleCompleted --> PAY
  SAL -- ReturnAccepted --> INV
  SAL -- ReturnAccepted --> PAY
  PAY -- PaymentConfirmed --> SAL
  PAY -- RefundCompleted --> SAL
  PRM -- price/discount query --> SAL
  CAT & INV & SAL & PAY & PRM & MKT -- events --> ANA
  ANA -- segments --> MKT
  INV -- LowStockDetected --> NOT

  IAM -.ACL.-> GOO
  PAY -.ACL.-> STR
  PAY -.ACL.-> SPI
  SAL -.ACL.-> SHO
  CAT -.ACL.-> SHO
  MKT -.ACL.-> META
  MKT -.ACL.-> TT
  SAL -.ACL.-> META
  NOT -.ACL.-> ESP
```

## Relationships

| Upstream → Downstream | Pattern | Notes |
|---|---|---|
| IAM (Keycloak + account-service) → every context | Shared kernel lib `gnango-kernel`: `ShopId`, `UserId`, `Role`, `Money` | Only IDs and value objects are shared; shop/role context arrives from the gateway |
| Catalog → Inventory, Sales, Promotions, Marketing | Customer/supplier via published read API | Downstream keeps snapshots (name, price at time of sale), never live references to mutable fields |
| Inventory → Marketing | Domain event `SupplyReceived` | Triggers campaign draft generation |
| Sales ↔ Payments | Events (`SaleCompleted`, `PaymentConfirmed`, `RefundCompleted`) | Payments owns money movement; Sales owns business status |
| Every context → Analytics | Events → read models (CQRS) | Analytics never writes back; it only *suggests* |
| Shopify, Meta, TikTok, Stripe, SPI, Google | **Anti-corruption layer** per provider in `infrastructure/` | External models never enter the domain |

## Main domain events

| Event | Raised by | Consumed by |
|---|---|---|
| `ShopCreated` | IAM | Catalog (default category, location), Notifications (welcome) |
| `ProductCreated` / `ProductUpdated` | Catalog | Shopify/Meta/TikTok sync, Analytics |
| `SupplyReceived(supply_id, lines)` | Inventory | Catalog (cost update), Marketing (campaign draft), Payments (provider payable, R2), Analytics |
| `StockChanged(variant_id, location_id, delta, reason)` | Inventory | Shopify/TikTok stock sync, Analytics |
| `LowStockDetected` | Inventory | Notifications |
| `OrderReceived(channel)` | Sales | Inventory (reserve) |
| `SaleCompleted` | Sales | Inventory (decrement), Payments (cashback schedule), Analytics, Marketing (customer stats) |
| `PaymentConfirmed` / `PaymentFailed` | Payments | Sales |
| `ReturnAccepted` | Sales | Inventory (restock/loss), Payments (refund) |
| `RefundCompleted` | Payments | Sales, Analytics, external channel (Shopify) |
| `CashbackCredited` / `CashbackReversed` | Payments | Notifications, Analytics |
| `CampaignApproved` / `ChannelPostPublished` | Marketing | Channel adapters, Analytics |
| `NewsletterSent` | Marketing | Analytics |

Events are written to an **outbox table** in the same transaction as the aggregate, relayed to the RabbitMQ topic exchange `gnango.events` with routing key `<context>.<aggregate>.<event>.v<major>` (e.g. `inventory.supply.received.v1`), and consumed at-least-once by idempotent handlers with an inbox table. See [messaging](../architecture/overview.md#messaging-with-rabbitmq).

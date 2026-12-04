# Domain model

Aggregates per bounded context, with the invariants each one protects. Every aggregate carries `shop_id`. All money uses the `Money` value object.

## Shared value objects

| Value object | Rules |
|---|---|
| `Money(amount_minor: int, currency: Currency)` | `Currency ∈ {XOF, EUR, USD}`; XOF exponent 0, EUR/USD exponent 2; arithmetic only within the same currency; conversion only via `ExchangeRate` |
| `ExchangeRate(from, to, rate: Decimal, as_of)` | EUR↔XOF fixed at 655.957; USD rates daily, stored on each converted document |
| `Quantity(value: Decimal, unit)` | ≥ 0 on documents; signed only on `StockMovement`; units: piece, kg, l, m |
| `Percentage` | 0–100, 2 decimals |
| `PhoneNumber` | E.164 normalised (`+221…`, `+225…`); main customer key |
| `Sku`, `Barcode` (EAN-13/UPC/QR) | Sku unique per shop, Barcode checksum validated |
| `Period(start, end)` | start < end; used by promotions, reports |

## Identity & Access

**`Shop`** (root): name, country, base currency, tax rate, languages, return window, cashback settings, members.
- ≥ 1 active `OWNER` member at all times.
- Plan limits (vendors, products) checked on add.

**`User`**: Google subject (`sub`), email (verified), name, avatar, locale. A user can be a member of several shops.

**`Invitation`**: email, role, expiry, status. Accepting requires the same verified email.

## Catalog

**`Product`** (root) → `Variant[]`: name, category, brand, description, images, tax, active, attributes (size, colour), per-variant SKU, barcode, sale prices per currency, min stock.
- ≥ 1 variant; SKUs unique within the shop.
- Sale price ≥ 0; base-currency price required.
- Cost price is **not** set here directly: it's maintained by Inventory events (`SupplyReceived`) and stored as a read-only projection.

**`Category`** (root): name, parent (max depth 2).

**`Provider`** (root): name, contacts, payment terms, lead time days.

## Inventory

**`Supply`** (root) → `SupplyLine[]`: provider, status, currency, lines (variant, qty ordered, qty received, unit cost), fees, discount, received_at.
- Status transitions: `draft → ordered → received | partially_received`; `draft|ordered → cancelled`.
- `receive(lines)` raises `SupplyReceived`; received quantities ≤ ordered + tolerance (configurable).
- Lines are immutable once received.

**`StockItem`** (root, per variant × location): `on_hand`, `reserved`, `avg_cost`, `min_level`.
- `on_hand` changes only via `apply(movement)`, which records a `StockMovement`.
- `available = on_hand − reserved`; `on_hand ≥ 0` unless shop allows negative stock.
- Weighted-average cost: `new_avg = (on_hand × avg + qty_in × unit_cost_with_fees) / (on_hand + qty_in)`.

**`StockCount`** (root): scope, counted lines, status (`open → submitted → approved`). Approval emits `count` movements for differences.

## Sales

**`Order`** (root): channel, external ref (Shopify id, WhatsApp chat), customer, lines, status.
- `pending → confirmed → paid → delivered`; `pending|confirmed → cancelled` (releases reservation).

**`Sale`** (root) → `SaleLine[]`, `AppliedDiscount[]`: channel, vendor, customer?, currency, lines (variant, name snapshot, qty, unit price, unit cost snapshot), discounts, totals, status (`open → paid`, `paid → partially_returned | returned`).
- Totals = Σ lines − discounts + tax; never negative.
- Manual discount ≤ vendor's allowed max.
- `complete()` requires confirmed payments ≥ total; raises `SaleCompleted`.
- Line cost snapshot is taken at completion (for exact historical margin).

**`Return`** (root): sale, lines (qty ≤ sold − already returned), reason, condition, refund method, status (`requested → approved → completed | rejected`).
- Must be within the return window unless owner overrides (audited).

**`Customer`** (root): phone, name, email, consents (per channel, with timestamp and source), tags, stats projection (first/last purchase, count, total, RFM).

## Payments

**`Payment`** (root): sale/order, method, money, provider ref, status (`pending → confirmed | failed | expired`), idempotency key.
- Confirmed only via provider webhook or cash/store-credit action.

**`Refund`** (root): payment, money, method, status, provider ref.
- Σ refunds of a payment ≤ payment amount.

**`Wallet`** (root, per customer): balance, entries (`cashback_pending`, `cashback_available`, `spent`, `reversed`, `expired`, `manual`).
- Balance never negative; cashback becomes available after the return window; expiry job emits `expired` entries.

**`CashSession`**: register, vendor, opening float, expected, counted, difference.

## Pricing & Promotions

**`Promotion`** (root): name, period, targets (products/categories/all), channels, type (`percent`, `amount_off`, `fixed_price`, later `bxgy`, `bundle`), value, code?, usage limit/count, status.
- Doesn't overlap with another promotion on the same target and channel unless marked "stackable".
- Warns (doesn't block) when resulting price < cost.

**`PricingService`** (domain service): given cart, channel, customer, time → applicable promotions and best price, explained line by line.

## Marketing

**`Campaign`** (root) → `ChannelPost[]`: source (supply id / manual), products, status (`draft → approved → scheduled → published | partially_failed`), attribution code.
- Only `owner` approves. A post can't be published before approval.
- One post per connected channel; each post's text respects the channel limits (e.g. Instagram 2 200 chars, 30 hashtags; WhatsApp template rules).

**`Newsletter`** (root): segment, channel, subject, content blocks, schedule, status, stats.
- Recipients = segment ∩ consent(channel) at send time; unsubscribed customers are always excluded.

**`Segment`**: rule (e.g. `rfm_top_20_percent`, `bought_category(X) in last 90 days`, `lapsed > 60 days`), materialised daily.

## Analytics (read side only)

Projections fed by events, see [dashboards.md](../analytics/dashboards.md): `daily_sales_by_channel`, `product_performance`, `customer_category_stats`, `stock_snapshot_daily`, `promotion_performance`, `campaign_performance`, `profit_report`.

# Glossary: ubiquitous language

UI language is French first. Code is English. This table is the single mapping between them.

| Code (EN) | UI (FR) | Definition |
|---|---|---|
| `Shop` | Boutique | A tenant: one business with its catalogue, stock, staff and settings. All data belongs to exactly one shop |
| `Member` | Membre | A user's membership in a shop, with a role |
| `Role.ADMIN` | Administrateur | Gnango platform staff. Not a shop role |
| `Role.OWNER` | Propriétaire / Gérant | Full control of one shop, sees costs and profit |
| `Role.VENDOR` | Vendeur | Shop staff: sells, receives supplies, takes returns; does not see costs/profit |
| `Product` | Produit / Article | Something the shop sells. Has one or more `Variant`s |
| `Variant` | Déclinaison | A sellable unit with its own stock (size, colour). A simple product has one default variant |
| `Sku` | Référence | Shop-unique code of a variant |
| `Category` | Catégorie | Two-level grouping of products |
| `Provider` | Fournisseur | Who the shop buys from |
| `Supply` | Arrivage / Approvisionnement | A delivery of goods from a provider: lines of variant × quantity × unit cost |
| `Location` | Emplacement / Dépôt | Where stock is held (shop floor, warehouse) |
| `StockMovement` | Mouvement de stock | A signed quantity change with a reason; stock = sum of movements |
| `StockCount` | Inventaire | Physical count that produces adjustment movements |
| `CostPrice` | Prix d'achat / Prix de revient | Weighted-average unit cost including allocated fees |
| `SalePrice` | Prix de vente | Price shown to customers, in a currency |
| `Channel` | Canal de vente | Where a sale came from: store, shopify, facebook, instagram, whatsapp, tiktok, other_online |
| `Sale` | Vente | A paid (or being paid) transaction with lines, discounts, payments |
| `Order` | Commande | A customer request from an online channel, before it's paid/fulfilled |
| `Payment` | Paiement / Encaissement | Money received for a sale, by one method |
| `PaymentMethod` | Moyen de paiement | cash, stripe, spi, mobile_money, store_credit |
| `Return` | Retour | Goods brought back from a sale |
| `Refund` | Remboursement | Money given back for a sale/return |
| `StoreCredit` / `Wallet` | Avoir / Cagnotte | Customer balance usable as payment |
| `Cashback` | Cashback / Remise fidélité | Percentage of a paid sale credited to the customer's wallet |
| `Promotion` | Promotion | A time-bound price rule on products/categories/channels |
| `Discount` | Remise | A reduction applied on a sale or line (manual or from a promotion) |
| `PromoCode` | Code promo | Text code that activates a promotion |
| `Campaign` | Campagne | Marketing content generated for a supply, published to one or more channels |
| `ChannelPost` | Publication | The campaign as adapted and published on one channel |
| `Customer` | Client | A person who buys; identified mainly by phone number |
| `Consent` | Consentement | Customer's permission to receive marketing per channel (email, WhatsApp, SMS) |
| `Segment` | Segment | A computed group of customers (best customers, lapsed, by category) |
| `Newsletter` | Newsletter / Lettre d'info | A message sent to a segment |
| `RfmScore` | Score fidélité | Recency, frequency, monetary score used to find best customers |
| `GrossMargin` | Marge brute | Net sales − cost of goods sold |
| `ProfitReport` | Rapport de rentabilité | Weekly/monthly analysis with recommendations |
| `Money` | Montant | Amount in integer minor units + currency (XOF 0 decimals, EUR/USD 2) |
| `CashUp` | Clôture de caisse | End-of-day comparison of expected vs counted cash |

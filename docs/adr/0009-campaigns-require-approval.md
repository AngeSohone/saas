# 0009. Campaigns are generated automatically but published only after owner approval

- **Status:** Accepted
- **Date:** 2026-12-04

## Context

Each supply should produce campaigns for Facebook, Instagram, WhatsApp and TikTok. Publishing wrong prices or awkward generated text on a shop's public pages damages it, and Meta/WhatsApp rules (templates, opt-in) must be respected.

## Decision

marketing-service generates drafts automatically on `inventory.supply.received.v1` (deterministic templates in R1, optional LLM variants in R2). Nothing is published until an `owner` approves; owners may enable auto-publish per channel later (R2) after N approved campaigns. Share mode (download + native share) works without any API connection. Prompts to an LLM never include customer data.

## Consequences

- Positive: safe by default, works for shops with no API connections from day one, builds trust before automation.
- Negative: one extra step for the owner, kept to a single "Publier" tap with per-channel previews.

## Implementation notes (R1, 2026-12-05)

- A campaign is one per supply and lists the received products. Each publish sends them as **catalog items**, not free-text posts: Facebook Shop and WhatsApp Business through the shop's Meta catalog (`items_batch`), and TikTok Shop once its adapter exists. This is the only form that carries a price and a buy link.
- Each item links to its Gnango payment page, `/p/{shop}/{product}?v={variant}&c={campaign}`, where the buyer picks a quantity and pays by SPI QR (UEMOA) or card (Stripe). `c` attributes the sale to the campaign.
- **Shop connection:** a platform admin enters the shop's Meta catalog ids and TikTok shop id. Gnango's platform credentials publish; no OAuth per shop in R1.
- **Two sources:** a supply's campaign (its received products, with quantities) or one product's own campaign, published from the product page. Both are idempotent: one per supply or per product, so publishing again updates the same listings.
- **At least one photo and a price** are required to publish a product (photos: 4 per product).
- **Product data is read at publish time:** a photo or price added after the reception is used. Items without a photo or price are skipped and flagged.
- **Dev:** sandbox publishers only. Real publishing outside dev requires credentials; a sandbox is refused there.

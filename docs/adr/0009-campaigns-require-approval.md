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

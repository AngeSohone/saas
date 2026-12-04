# 0004. Money as integer minor units; XOF, EUR, USD

- **Status:** Accepted
- **Date:** 2026-12-04

## Context

Shops sell in XOF (FCFA, no decimals), some in EUR or USD (diaspora, online). The existing code uses `Decimal` floats-in-disguise and non-ISO currency names.

## Decision

`Money(amount_minor: int, currency)` in `gnango-kernel`; ISO 4217 codes; exponents XOF 0, EUR 2, USD 2; stored as `BIGINT` + `CHAR(3)`; arithmetic only within one currency; conversion through `ExchangeRate` stored on each document. EUR↔XOF uses the fixed parity 655.957; USD uses a daily rate. Each shop has a base currency for reporting. Stripe receives XOF as a zero-decimal currency.

## Consequences

- Positive: exact totals, no rounding drift, simple JSON (`{"amount": 15000, "currency": "XOF"}`).
- Negative: every UI must format with the currency exponent; data migration from the existing app converts values and codes.

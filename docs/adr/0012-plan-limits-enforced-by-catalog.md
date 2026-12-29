# 0012. Catalog enforces the plan's product cap and photo and video storage quota from account events

- **Status:** Accepted
- **Date:** 2026-12-29

## Context

Each plan (`starter`, `standard`, `business`) has limits that the admin can edit: users, products and, from now on, storage for product photos and videos. Account owns the plans and subscriptions. Catalog owns products and their media. Services only talk through events (ADR-0003). Before this decision, `max_products` was published but nothing enforced it, and a shop could upload photos and videos without limit.

## Decision

- **A new plan limit `max_storage_mb`.** It is part of the plan and can be edited by the admin like the others. The defaults are Starter 1024 MB, Standard 5120 MB and Business 20480 MB. An empty value means unlimited.
- **Catalog keeps a projection of each shop's limits.** It builds the `shop_limits` table (with RLS) from `account.subscription.changed.v1`. The event carries `max_products` and `max_storage_mb`. An event older than the stored `aggregateversion` is ignored.
- **When an admin edits a plan, account republishes `account.subscription.changed.v1` to every shop on that plan**, so the new limits reach catalog without a subscription change.
- **Product cap.** Only active products count, so archiving a product makes room. The cap is checked:
  - when a product is created;
  - when a product is taken out of the archive;
  - when a file is imported. An import that would exceed the cap writes nothing.

  A refusal is 422 `PRODUCT_LIMIT_REACHED`.
- **Storage quota.** The quota counts the files under `products/{shop}/` that any product references, archived products included. It also counts the files uploaded in the last 24 hours, because a product being created has not saved its photos yet. The quota is checked before a photo or video is stored. A refusal is 422 `STORAGE_LIMIT_REACHED`.
- **Nothing is deleted.** A photo removed from every product stops counting after a day, but it stays on disk, because a campaign or a social catalogue may still show it.
- **Fail-open.** A shop with no limits row (opened before this change, or before the event arrived) is unlimited until account announces its plan.

## Consequences

- An upgrade or a plan edit takes effect within the worker's delay. Until then, the old limit still applies.
- Two uploads made at the same time may both pass and exceed the quota by one file at most. A photo can weigh up to 10 MB and a video up to 40 MB. This is accepted.
- Measuring usage lists the shop's media folder on every upload. That is cheap on local disk. An object store will need a stored counter.

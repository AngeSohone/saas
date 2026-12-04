# Gnango: plan and design documents

Read in this order:

| # | Document | Answers |
|---|---|---|
| 1 | [product/vision-and-scope.md](product/vision-and-scope.md) | Who is it for, what problem it solves, what's in and out of each release |
| 2 | [product/requirements.md](product/requirements.md) | Every feature as user stories with acceptance criteria (IDs used everywhere else) |
| 3 | [product/ux-principles.md](product/ux-principles.md) | How "easy enough for any shop" is achieved, key screens and flows |
| 4 | [domain/glossary.md](domain/glossary.md) | The ubiquitous language (FR ↔ EN ↔ code) |
| 5 | [domain/context-map.md](domain/context-map.md) | Bounded contexts and the events between them |
| 6 | [domain/model.md](domain/model.md) | Aggregates, invariants and domain events per context |
| 7 | [architecture/overview.md](architecture/overview.md) | Containers, repo layout, tech stack, multi-tenancy, money, jobs |
| 8 | [architecture/integrations.md](architecture/integrations.md) | Google, Stripe, BCEAO SPI, Shopify, Meta, TikTok, email, Excel |
| 9 | [architecture/security.md](architecture/security.md) | Roles and permissions, tenant isolation, payments compliance, personal data |
| 10 | [architecture/api.md](architecture/api.md) | REST resources and conventions |
| 11 | [analytics/dashboards.md](analytics/dashboards.md) | Every dashboard metric, defined precisely, and the profit analysis |
| 12 | [plan/roadmap.md](plan/roadmap.md) | Milestones, deliverables, order of work |
| 13 | [plan/existing-codebase.md](plan/existing-codebase.md) | What to reuse from the current `gnango` repository and what to fix first |
| 14 | [plan/open-questions.md](plan/open-questions.md) | Decisions and information still needed from the business side |
| n/a | [adr/](adr/) | Architecture decisions specific to Gnango |

Shared engineering standards: [../../docs](../../docs/README.md).

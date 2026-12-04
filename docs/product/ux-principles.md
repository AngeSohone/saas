# UX principles: "anyone with a shop can use it"

## Principles

1. **Phone first.** Every screen is designed at 360 px wide first. The web back office scales up from there.
2. **Three taps.** Sell, receive a supply, check stock, see today's profit: each ≤ 3 taps from home.
3. **Start from what they already have.** Excel files, photos of delivery notes, WhatsApp. Never ask to retype a catalogue.
4. **Plain words, their words.** French by default, English available. Business terms from the [glossary](../domain/glossary.md) in their everyday form: *Fournisseur*, *Arrivage*, *Vente*, *Retour*, *Bénéfice*. Never *SKU* or *aggregate* in the UI ("Référence" instead of SKU).
5. **Nothing irreversible without a summary.** Imports, refunds, campaign publishing: show what will happen, then confirm. Undo where possible.
6. **Explain numbers.** Each KPI has a one-line "what this means" and a "what to do" hint.
7. **Forgiving input.** Accept `15000`, `15 000`, `15.000 F`, `15k`; phone numbers with or without `+221`; product search tolerant to typos.
8. **Works on bad networks.** Skeleton screens, optimistic UI, offline POS, compressed images.
9. **Accessible.** WCAG 2.2 AA contrast, 44 px touch targets, large-text mode, icons always with labels.

## Onboarding wizard (first sign-in)

```text
1. Shop name, country, currency (XOF / EUR / USD), language      (prefilled from Google + phone locale)
2. "How do you track your products today?"
     ○ Excel file  →  upload → auto-mapping → preview → import
     ○ Nothing yet →  add 3 products with camera + price
     ○ Shopify     →  connect store (R2)
3. Providers: upload Excel or skip
4. Invite staff (optional)
5. Connect social pages (optional, skippable): Facebook / Instagram / WhatsApp / TikTok
6. "Make your first sale" guided tour on the POS
```

Target: first sale in under 15 minutes.

## Navigation

| Mobile (bottom bar) | Web (side bar) |
|---|---|
| Accueil · Vendre · Stock · Arrivages · Plus | Tableau de bord · Ventes · Produits · Stock · Arrivages · Fournisseurs · Clients · Promotions · Campagnes · Newsletter · Rapports · Paramètres |

`vendor` sees only Vendre, Stock, Arrivages, Retours, and their own sales. No cost prices or profit.

## Key screens

| Screen | Essentials |
|---|---|
| **POS (Vendre)** | Search + scan bar on top; product grid with photos; cart sheet; big "Encaisser" button; payment picker (Espèces, SPI QR, Carte, Avoir); receipt share via WhatsApp |
| **Arrivage (supply)** | Pick provider → scan/add products → qty + cost → "Réceptionner". Then a "Créer la campagne" card |
| **Import Excel** | Drop zone + template download; mapping table with detected columns; preview with green/orange/red rows; "Importer 248 produits" |
| **Campagne** | Per-channel preview cards (looks like the real post), editable text, product picker, schedule, "Publier" / "Partager" |
| **Tableau de bord** | Today, week, month tabs; KPI tiles; sales-by-channel chart; top products; alerts; "Rapport de la semaine" card |
| **Retour** | Find sale (scan receipt QR / phone number) → select lines → condition → refund method → confirm |

## Design system

- Web: React + Tailwind + shadcn/ui (Radix) components; mobile: Expo + a shared token set (colours, spacing, typography) so both look like one product.
- Charts follow the shared data-visualisation rules (one palette, readable in light/dark).
- Money formatting via `Intl.NumberFormat` with the shop locale: `15 000 FCFA`, `22,87 €`, `$24.10`.

## Validating "easy to use"

- Five-user hallway tests per release with real shop owners (record task time and errors on: import catalogue, make a sale, receive a supply, publish a campaign, take a return).
- Product analytics on funnel drop-offs (onboarding, import, first sale), with no personal data in events.
- Release gate: each core task completed unaided by ≥ 4/5 testers.

# WhatsApp: customer consent and the message to get approved by Meta

Gnango sends a shop's news on WhatsApp only to customers who said yes. Each shop has its own customer
record, so consent is per shop (`whatsapp_consent` on the customer: `unknown`, `requested`, `granted`,
`declined`, `withdrawn`, with when and how: `shop`, `checkout`, `reply`).

## When the customer gives consent

There are three moments. Each one is stored with its source, so it is always known when and how a customer said yes.

| # | When | How | Source |
|---|---|---|---|
| 1 | **At payment** (payment page, link or QR code) | An unticked box: "I agree that *shop* may contact me on WhatsApp, at this number, to send me its news and offers. This is optional: I can reply STOP at any time." The customer ticks it themselves. | `checkout` |
| 2 | **In the shop or by phone** | The customer says yes; the owner or a seller records it on the customer's page ("He agreed"). | `shop` |
| 3 | **By answering a WhatsApp message** | The shop sends the opt-in message below from the customer's page ("Ask for consent"). The customer taps *Yes* or *No*. Only an answer to a request that was really sent counts: an unsolicited "yes" is not consent. | `reply` |

Consent is per shop. Each shop has its own customer record, even when the same person buys from several shops.

### What takes consent away

- **No** to the opt-in message: the customer is never asked again.
- **STOP**, as free text, at any time: it applies to the customer record of that phone number in **every** shop, and nothing more is sent.
- In both cases a shop cannot switch the customer back to *agreed*. Only the customer's own act can.

Only customers whose consent is `granted` receive the shop's announcements ("Send to customers" on a product's
WhatsApp publication). Everyone else (`unknown`, `requested`, `declined`, `withdrawn`) is left out.

### Which moment to prefer

Sending the opt-in message to a customer who has not ticked the box is the part Meta's policies are strictest
about. Prefer moments 1 and 2, and use moment 3 for customers who gave their number and agreed to be contacted on
WhatsApp.

## The message to submit to Meta (template `gnango_optin`)

Create it in WhatsApp Manager → Message templates, in both languages. Meta decides the category
(it will most likely be *Marketing*) and may ask for changes: wait for the **Approved** status before
setting `WHATSAPP_OPTIN_TEMPLATE` and sending anything.

| | Français (`fr`) | English (`en`) |
|---|---|---|
| Body | Bonjour, {{1}} souhaite vous contacter sur WhatsApp, à ce numéro, pour vous envoyer ses nouveautés et ses offres. C'est facultatif. Acceptez-vous ? | Hello, {{1}} would like to contact you on WhatsApp, at this number, to send you its news and offers. This is optional. Do you agree? |
| Footer | Répondez STOP à tout moment pour ne plus recevoir de messages. | Reply STOP at any time to stop receiving messages. |
| Button 1 (quick reply) | Oui, j'accepte | Yes, I agree |
| Button 2 (quick reply) | Non merci | No thanks |

`{{1}}` is the shop's name. Sample value for the review: `Boutique Awa`. Gnango fills the two buttons'
payloads with `OPTIN_YES:<customer id>` and `OPTIN_NO:<customer id>`, which is how the answer finds the
right customer.

## The announcement sent to customers who said yes (template `gnango_news`)

"Send to customers" on a product's WhatsApp publication sends this message, one per customer, only to the shop's
customers whose consent is `granted` (owner only; a retry with the same Idempotency-Key never sends twice).
Submit it to Meta like the opt-in message, and wait for **Approved** before setting `WHATSAPP_NEWS_TEMPLATE`.

| | Français (`fr`) | English (`en`) |
|---|---|---|
| Body | Bonjour, {{1}} vous présente : {{2}}. Voir et payer en ligne : {{3}} | Hello, {{1}} presents: {{2}}. See and pay online: {{3}} |
| Footer | Répondez STOP à tout moment pour ne plus recevoir de messages. | Reply STOP at any time to stop receiving messages. |

`{{1}}` shop name, `{{2}}` product name, `{{3}}` link. Sample values for the review: `Boutique Awa`, `Wax pagne 6 yards`,
`https://gnango.example/p/…`. Set `PUBLIC_API_URL` so the link is the share page (it carries the preview card);
without it the link is the payment page. Meta will most likely class it as *Marketing* (paid per message, outside the
24-hour window). Up to 500 customers per announcement; a customer whose message WhatsApp refuses is counted as
failed and does not stop the others. A shop that has not set WhatsApp up gets `WHATSAPP_UNAVAILABLE`.

## Setting it up

1. A WhatsApp Business account and a phone number for Gnango (Meta Business Manager → WhatsApp).
2. Settings of the sales service (secret store in production; none of them is returned by the API):
   `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`,
   `WHATSAPP_OPTIN_TEMPLATE` (default `gnango_optin`).
3. Register the webhook `https://<api>/api/v1/public/webhooks/whatsapp` in the Meta app (field `messages`) with
   the verify token. The gateway must route it to the sales service without a JWT. Requests are checked with
   the app secret (`X-Hub-Signature-256`).
4. In dev, the sandbox messenger sends nothing: the request is only recorded.

## What to check with Meta

- Messages sent outside the 24-hour window are paid per message; the price depends on the category and country.
- The adapter (`sales/infrastructure/whatsapp.py`) follows Meta's documented Cloud API but has not been tested
  against Meta: confirm the API version and field names on the account.

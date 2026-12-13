# WhatsApp: customer consent and the message to get approved by Meta

Gnango sends a shop's news on WhatsApp only to customers who said yes. Each shop has its own customer
record, so consent is per shop (`whatsapp_consent` on the customer: `unknown`, `requested`, `granted`,
`declined`, `withdrawn`, with when and how: `shop`, `checkout`, `reply`).

## How a customer says yes

1. **On the payment page**: an unticked box, "I agree to receive this shop's news on WhatsApp". Source `checkout`.
2. **In the shop** (in person, by phone): the owner or a seller records it on the customer's page. Source `shop`.
3. **By answering a WhatsApp message**: the shop sends the opt-in message below; the customer taps *Yes* or
   *No*. Source `reply`. Only an answer to a request that was sent counts.

A customer who answers *No*, or sends **STOP** at any time (any shop's record of that number), is never asked
or messaged again; a shop cannot switch that back, only the customer's own act can.

## The message to submit to Meta (template `gnango_optin`)

Create it in WhatsApp Manager → Message templates, in both languages. Meta decides the category
(it will most likely be *Marketing*) and may ask for changes: wait for the **Approved** status before
setting `WHATSAPP_OPTIN_TEMPLATE` and sending anything.

| | Français (`fr`) | English (`en`) |
|---|---|---|
| Body | Bonjour, {{1}} aimerait vous envoyer ses nouveautés et ses offres par WhatsApp. Acceptez-vous de les recevoir ? | Hello, {{1}} would like to send you its news and offers on WhatsApp. Do you agree to receive them? |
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

- Sending the opt-in request to a customer who has not ticked the box is the part Meta's policies are
  strictest about: prefer the payment-page box and in-shop consent, and use the message for customers who gave
  their number and agreed to be contacted on WhatsApp.
- Messages sent outside the 24-hour window are paid per message; the price depends on the category and country.
- The adapter (`sales/infrastructure/whatsapp.py`) follows Meta's documented Cloud API but has not been tested
  against Meta: confirm the API version and field names on the account.

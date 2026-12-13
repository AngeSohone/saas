# Order emails (Europe shops)

A shop in the European market (`market = europe`, for example France) emails its customers about each order.
Other markets send nothing: their customers are reached by WhatsApp.

| When | Email | Event |
|---|---|---|
| The customer's payment is confirmed | Thanks, the order is received and is being prepared for delivery, summary with VAT, link to the order page | `sales.order.paid.v1` |
| The owner or a seller saves the carrier and tracking code on the order | Carrier, tracking number and a tracking link | `sales.order.shipped.v1` |

- **Where the address comes from:** the payment page asks for it (required in Europe, checked before the button
  works). A vendor can also type it when ringing up an online sale. It is stored on the order, and shown to the
  shop on the order card.
- **Language:** the customer's own (the language of the page they ordered from), French or English.
- **Sent by:** the sales worker, from the order's events, over SMTP. A provider failure makes the message be
  retried; the same event delivered twice sends one email. Saving the same tracking code twice sends nothing.
- **Tracking in the back office:** order page, "Suivi de livraison" card (any shop member who can manage orders).
  The same information is on the customer's order page.

## Configuration (sales worker)

| Variable | Meaning |
|---|---|
| `SMTP_HOST`, `SMTP_PORT` (587) | your provider's SMTP server (SES, Brevo, Resend, Postmark…) |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | its credentials (secret: Vault in production) |
| `SMTP_STARTTLS` (true) | `false` only for the local Mailpit |
| `SMTP_SENDER` | `Gnango <no-reply@your-domain>`: the shop's name is shown as "Shop via Gnango" |
| `WEB_APP_URL` | the public web address used in the links |

Unset `SMTP_HOST`: nothing is sent and the worker logs "email not sent". In production, set up SPF, DKIM and
DMARC for the sending domain, or the emails land in spam.

In dev, `make up` starts Mailpit: every email is caught and readable at http://localhost:8025.
Not tested against a real provider.

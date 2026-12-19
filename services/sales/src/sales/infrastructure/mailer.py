# ruff: noqa: E501, RUF001
"""The customer's emails about an order, over SMTP (any provider: SES, Brevo, Resend, Postmark… or Mailpit in dev).

Two messages, in the customer's language (French or English): the order is received and is being prepared for
delivery (with thanks), then it is shipped (carrier and tracking code). Plain text and HTML, no tracking pixel,
no image: the customer's data goes to the SMTP provider and nowhere else. Not tested against a real provider.
"""

from __future__ import annotations

import html
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr

from sales.domain.model import Order, ShopProfile

log = logging.getLogger(__name__)
SYMBOLS = {"EUR": "€", "USD": "$", "XOF": "F CFA"}

TEXTS = {
    "fr": {
        "received_subject": "Merci pour votre commande {number} · {shop}",
        "received_title": "Merci pour votre commande !",
        "received_body": "{shop} a bien reçu votre commande {number} et la prépare pour la livraison. Nous vous écrirons dès qu'elle sera expédiée, avec son numéro de suivi.",
        "shipped_subject": "Votre commande {number} est expédiée · {shop}",
        "shipped_title": "Votre commande est en route",
        "shipped_body": "{shop} a confié votre commande {number} au transporteur.",
        "carrier": "Transporteur",
        "code": "Numéro de suivi",
        "follow": "Suivre mon colis",
        "items": "Votre commande",
        "total": "Total",
        "vat": "dont TVA",
        "delivery": "Livraison",
        "view": "Voir ma commande",
        "review_subject": "Que pensez-vous de votre achat ? · {shop}",
        "review_title": "Votre avis compte",
        "review_body": "Vous avez reçu votre commande {number} de chez {shop}. Prenez une minute pour noter ce que vous avez acheté : cela aide les autres clients et la boutique.",
        "review_cta": "Donner mon avis",
        "thanks": "Merci de votre confiance.",
        "footer": "Cet e-mail concerne votre commande chez {shop}. Répondez à {shop} pour toute question.",
    },
    "en": {
        "received_subject": "Thank you for your order {number} · {shop}",
        "received_title": "Thank you for your order!",
        "received_body": "{shop} has received your order {number} and is preparing it for delivery. We will email you as soon as it ships, with its tracking number.",
        "shipped_subject": "Your order {number} has shipped · {shop}",
        "shipped_title": "Your order is on its way",
        "shipped_body": "{shop} has handed your order {number} to the carrier.",
        "carrier": "Carrier",
        "code": "Tracking number",
        "follow": "Track my parcel",
        "items": "Your order",
        "total": "Total",
        "vat": "incl. VAT",
        "delivery": "Delivery",
        "view": "View my order",
        "review_subject": "How was your purchase? · {shop}",
        "review_title": "Your opinion matters",
        "review_body": "You received your order {number} from {shop}. Take a minute to rate what you bought: it helps other customers and the shop.",
        "review_cta": "Write my review",
        "thanks": "Thank you for your trust.",
        "footer": "This email is about your order with {shop}. Reply to {shop} with any question.",
    },
}


def money(amount: object, lang: str) -> str:
    """12.9 EUR -> `12,90 €` (fr) or `€12.90` (en)."""
    value = f"{amount.to_decimal():.{amount.currency.exponent}f}"  # type: ignore[attr-defined]
    symbol = SYMBOLS.get(amount.currency.value, amount.currency.value)  # type: ignore[attr-defined]
    if lang == "fr":
        return f"{value.replace('.', ',')} {symbol}"
    return f"{symbol}{value}" if symbol in ("€", "$") else f"{value} {symbol}"


def render(kind: str, order: Order, shop: ShopProfile, status_url: str) -> tuple[str, str, str]:
    """(subject, text, html) of the `received` or `shipped` email."""
    lang = order.language if order.language in TEXTS else "fr"
    t = TEXTS[lang]
    fields = {"number": order.number, "shop": shop.name}
    title, intro = t[f"{kind}_title"], t[f"{kind}_body"].format(**fields)
    subject = t[f"{kind}_subject"].format(**fields)
    name = order.buyer.name
    greeting = f"Bonjour {name}," if lang == "fr" else f"Hello {name},"

    rows: list[tuple[str, str]] = []
    if kind == "shipped":
        rows += [(t["carrier"], order.carrier or ""), (t["code"], order.tracking_code or "")]
    link = (
        (order.tracking_url, t["follow"])
        if kind == "shipped" and order.tracking_url
        else (status_url, t["view"])
    )
    lines = [f"{line.quantity} × {line.label}  {money(line.total, lang)}" for line in order.lines]
    summary = [(t["items"], "\n".join(lines))]
    if order.delivery_fee is not None:
        summary.append((t["delivery"], money(order.delivery_fee, lang)))
    summary.append((t["total"], money(order.total, lang)))  # type: ignore[arg-type]
    if not order.tax.is_zero():
        summary.append((t["vat"], money(order.tax, lang)))
    address = ""
    if order.delivery:
        address = ", ".join(x for x in (order.delivery.line, order.delivery.city) if x)

    text_parts = [greeting, "", intro, ""]
    text_parts += [f"{k}: {v}" for k, v in rows]
    text_parts += ["", *[f"{k}:\n{v}" if "\n" in v else f"{k}: {v}" for k, v in summary]]
    if address:
        text_parts += ["", f"{t['delivery']}: {address}"]
    text_parts += ["", f"{link[1]}: {link[0]}", "", t["thanks"], "", t["footer"].format(**fields)]
    text = "\n".join(text_parts)

    e = html.escape
    delivery_label = t["delivery"]
    cells = "".join(
        f"<tr><td style='padding:4px 12px 4px 0;color:#555'>{e(k)}</td><td><b>{e(v)}</b></td></tr>"
        for k, v in rows
    )
    items = "".join(f"<div>{e(x)}</div>" for x in lines)
    sums = "".join(
        f"<tr><td style='padding:2px 12px 2px 0;color:#555'>{e(k)}</td><td>{e(v)}</td></tr>"
        for k, v in summary[1:]
    )
    body = (
        f"<div style='font-family:Arial,sans-serif;max-width:520px;margin:auto;color:#1f2933'>"
        f"<h2 style='margin:0 0 8px'>{e(title)}</h2><p>{e(greeting)}</p><p>{e(intro)}</p>"
        f"{f'<table>{cells}</table>' if cells else ''}"
        f"<h3 style='margin:16px 0 4px'>{e(t['items'])}</h3>{items}<table style='margin-top:8px'>{sums}</table>"
        f"{f'<p><b>{e(delivery_label)}</b><br>{e(address)}</p>' if address else ''}"
        f"<p><a href='{e(link[0], quote=True)}' style='background:#1f6f5c;color:#fff;padding:10px 16px;border-radius:6px;text-decoration:none'>{e(link[1])}</a></p>"
        f"<p>{e(t['thanks'])}</p><p style='color:#777;font-size:12px'>{e(t['footer'].format(**fields))}</p></div>"
    )
    return subject, text, body


def render_review_invitation(
    order: Order, shop: ShopProfile, products: list[str], review_url: str
) -> tuple[str, str, str]:
    """(subject, text, html) of the email that invites the customer to review what they bought."""
    lang = order.language if order.language in TEXTS else "fr"
    t = TEXTS[lang]
    fields = {"number": order.number, "shop": shop.name}
    subject, title = t["review_subject"].format(**fields), t["review_title"]
    intro = t["review_body"].format(**fields)
    name = order.buyer.name
    greeting = f"Bonjour {name}," if lang == "fr" else f"Hello {name},"
    footer = t["footer"].format(**fields)
    lines = [greeting, "", intro, "", *[f"• {p}" for p in products], ""]
    text = "\n".join([*lines, f"{t['review_cta']}: {review_url}", "", t["thanks"], "", footer])
    e = html.escape
    items = "".join(f"<li>{e(p)}</li>" for p in products)
    body = (
        f"<div style='font-family:Arial,sans-serif;max-width:520px;margin:auto;color:#1f2933'>"
        f"<h2 style='margin:0 0 8px'>{e(title)}</h2><p>{e(greeting)}</p><p>{e(intro)}</p><ul>{items}</ul>"
        f"<p><a href='{e(review_url, quote=True)}' style='background:#1f6f5c;color:#fff;padding:10px 16px;border-radius:6px;text-decoration:none'>{e(t['review_cta'])}</a></p>"
        f"<p>{e(t['thanks'])}</p><p style='color:#777;font-size:12px'>{e(footer)}</p></div>"
    )
    return subject, text, body


class SmtpOrderMailer:
    def __init__(
        self,
        *,
        host: str,
        port: int = 587,
        username: str | None = None,
        password: str | None = None,
        sender: str,
        starttls: bool = True,
    ) -> None:
        self._host, self._port, self._user, self._password = host, port, username, password
        self._sender, self._starttls = sender, starttls

    def send_received(self, *, order: Order, shop: ShopProfile, status_url: str) -> None:
        self._send("received", order, shop, status_url)

    def send_shipped(self, *, order: Order, shop: ShopProfile, status_url: str) -> None:
        self._send("shipped", order, shop, status_url)

    def send_review_invitation(
        self, *, order: Order, shop: ShopProfile, products: list[str], review_url: str
    ) -> None:
        self._deliver(order, shop, *render_review_invitation(order, shop, products, review_url))

    def _send(self, kind: str, order: Order, shop: ShopProfile, status_url: str) -> None:
        self._deliver(order, shop, *render(kind, order, shop, status_url))

    def _deliver(self, order: Order, shop: ShopProfile, subject: str, text: str, body: str) -> None:
        message = EmailMessage()
        _, address = parseaddr(self._sender)
        message["From"] = formataddr((f"{shop.name} via Gnango", address))
        message["To"] = order.buyer.email or ""
        message["Subject"] = subject
        message["Date"] = formatdate(localtime=False)  # without them, spam filters score the message down
        message["Message-ID"] = make_msgid(domain=address.rpartition("@")[2] or None)
        message["Auto-Submitted"] = "auto-generated"  # a transactional message: no auto-reply loops
        message.set_content(text)
        message.add_alternative(body, subtype="html")
        with smtplib.SMTP(self._host, self._port, timeout=15) as smtp:
            if self._starttls:
                smtp.starttls()
            if self._user:
                smtp.login(self._user, self._password or "")
            smtp.send_message(message)


class NoMailer:
    """No SMTP server configured: nothing is sent, and the log says so (the order is not affected)."""

    def send_received(self, *, order: Order, shop: ShopProfile, status_url: str) -> None:
        log.warning("email not sent: SMTP is not configured", extra={"order": order.number})

    def send_shipped(self, *, order: Order, shop: ShopProfile, status_url: str) -> None:
        log.warning("email not sent: SMTP is not configured", extra={"order": order.number})

    def send_review_invitation(
        self, *, order: Order, shop: ShopProfile, products: list[str], review_url: str
    ) -> None:
        log.warning("email not sent: SMTP is not configured", extra={"order": order.number})

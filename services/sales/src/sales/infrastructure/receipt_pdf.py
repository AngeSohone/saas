"""Receipts as PDF (A5 portrait), in French: the language of the launch markets. Built with fpdf2's core
fonts, so text is folded to Latin-1 (no font files in the image)."""

from __future__ import annotations

import unicodedata
from datetime import UTC
from zoneinfo import ZoneInfo

from fpdf import FPDF
from gnango_kernel.money import Currency, Money

from sales.domain.model import Channel, PaymentMethod, Sale, ShopProfile
from sales.domain.phone import mask_phone

CHANNELS = {
    Channel.STORE: "En boutique",
    Channel.FACEBOOK: "Facebook",
    Channel.INSTAGRAM: "Instagram",
    Channel.WHATSAPP: "WhatsApp",
    Channel.TIKTOK: "TikTok",
    Channel.WEB: "Lien de paiement",
    Channel.OTHER: "Autre",
}
METHODS = {
    PaymentMethod.SPI: "Paiement instantane (SPI)",
    PaymentMethod.CARD: "Carte bancaire",
    PaymentMethod.CASH: "Especes",
    PaymentMethod.MOBILE_MONEY: "Mobile money",
}
SYMBOL = {Currency.XOF: "F CFA", Currency.EUR: "EUR", Currency.USD: "USD"}
TIMEZONES = {"CI": "Africa/Abidjan", "SN": "Africa/Dakar", "ML": "Africa/Bamako", "BF": "Africa/Ouagadougou",
             "TG": "Africa/Lome", "BJ": "Africa/Porto-Novo", "NE": "Africa/Niamey", "GW": "Africa/Bissau",
             "FR": "Europe/Paris", "BE": "Europe/Brussels"}  # fmt: skip


def latin1(text: str) -> str:
    for odd, plain in (("\u2019", "'"), ("\u2022", "*"), ("\u202f", " "), ("\u00a0", " ")):
        text = text.replace(odd, plain)
    try:
        return text.encode("latin-1").decode("latin-1")
    except UnicodeEncodeError:
        folded = unicodedata.normalize("NFKD", text)
        return folded.encode("latin-1", "ignore").decode("latin-1")


def money(m: Money) -> str:
    exponent = m.currency.exponent
    units, cents = divmod(abs(m.amount_minor), 10**exponent) if exponent else (abs(m.amount_minor), 0)
    text = f"{units:,}".replace(",", " ")
    if exponent:
        text += f",{cents:0{exponent}d}"
    return f"{'-' if m.amount_minor < 0 else ''}{text} {SYMBOL.get(m.currency, m.currency.value)}"


class PdfReceipts:
    def pdf(self, sale: Sale, shop: ShopProfile) -> bytes:
        tz = ZoneInfo(TIMEZONES.get(shop.country or "", "UTC"))
        paid_at = sale.paid_at.astimezone(tz) if sale.paid_at.tzinfo else sale.paid_at.replace(tzinfo=UTC)
        doc = FPDF(format=(148, 210))  # A5, in mm
        doc.set_title(latin1(f"Recu {sale.receipt_number}"))
        doc.set_author(latin1(shop.name or "Gnango"))
        doc.set_margins(12, 12, 12)
        doc.add_page()
        width = doc.epw

        doc.set_font("Helvetica", "B", 15)
        doc.cell(width, 8, latin1(shop.name or "Boutique"), new_x="LMARGIN", new_y="NEXT")
        doc.set_font("Helvetica", "", 9)
        doc.set_text_color(90, 90, 90)
        doc.cell(width, 5, latin1(f"Recu n° {sale.receipt_number}"), new_x="LMARGIN", new_y="NEXT")
        doc.cell(width, 5, latin1(f"Commande {sale.order_number} - {paid_at:%d/%m/%Y %H:%M}"),
                 new_x="LMARGIN", new_y="NEXT")  # fmt: skip
        doc.ln(3)

        doc.set_text_color(0, 0, 0)
        rows = [
            ("Client", sale.buyer.name),
            ("Telephone", mask_phone(sale.buyer.phone)),
            ("Canal", CHANNELS.get(sale.channel, sale.channel.value)),
        ]
        if sale.buyer.social_handle and sale.channel not in (Channel.STORE, Channel.WEB, Channel.OTHER):
            rows.append(("Compte", sale.buyer.social_handle))
        rows.append(("Paiement", METHODS.get(sale.payment_method, sale.payment_method.value)))
        for label, value in rows:
            doc.set_font("Helvetica", "", 9)
            doc.cell(28, 5, latin1(label))
            doc.set_font("Helvetica", "B", 9)
            doc.cell(width - 28, 5, latin1(value)[:70], new_x="LMARGIN", new_y="NEXT")
        doc.ln(4)

        doc.set_font("Helvetica", "B", 9)
        doc.set_fill_color(240, 242, 240)
        doc.cell(width * 0.52, 7, "Article", fill=True)
        doc.cell(width * 0.1, 7, "Qte", align="R", fill=True)
        doc.cell(width * 0.19, 7, "Prix", align="R", fill=True)
        doc.cell(width * 0.19, 7, "Total", align="R", fill=True, new_x="LMARGIN", new_y="NEXT")
        doc.set_font("Helvetica", "", 9)
        for line in sale.lines:
            doc.cell(width * 0.52, 6, latin1(line.label)[:40])
            doc.cell(width * 0.1, 6, str(line.quantity), align="R")
            doc.cell(width * 0.19, 6, latin1(money(line.unit_price)), align="R")
            doc.cell(width * 0.19, 6, latin1(money(line.total)), align="R", new_x="LMARGIN", new_y="NEXT")
        if sale.delivery_fee:
            doc.cell(width * 0.81, 6, "Livraison")
            doc.cell(
                width * 0.19, 6, latin1(money(sale.delivery_fee)), align="R", new_x="LMARGIN", new_y="NEXT"
            )
        doc.ln(1)
        doc.line(doc.l_margin, doc.get_y(), doc.l_margin + width, doc.get_y())
        doc.ln(2)
        doc.set_font("Helvetica", "B", 12)
        doc.cell(width * 0.6, 8, "Total paye")
        doc.cell(width * 0.4, 8, latin1(money(sale.total)), align="R", new_x="LMARGIN", new_y="NEXT")
        if not sale.tax.is_zero():
            doc.set_font("Helvetica", "", 9)
            doc.cell(width * 0.6, 6, "dont TVA")
            doc.cell(width * 0.4, 6, latin1(money(sale.tax)), align="R", new_x="LMARGIN", new_y="NEXT")

        doc.ln(6)
        doc.set_font("Helvetica", "", 8)
        doc.set_text_color(110, 110, 110)
        doc.multi_cell(width, 4, latin1("Merci pour votre achat. Conservez ce recu : il vous sera demande "
                                        "pour tout retour ou echange."))  # fmt: skip
        doc.cell(width, 5, "Gnango", align="C")
        return bytes(doc.output())

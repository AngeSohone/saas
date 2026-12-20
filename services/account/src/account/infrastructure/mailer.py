# ruff: noqa: E501
"""Invitation emails over SMTP (any provider: OVH, Brevo, SES, Postmark, Resend… or Mailpit in dev)."""

from __future__ import annotations

import html
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr

log = logging.getLogger(__name__)

ROLES = {
    "fr": {"owner": "propriétaire", "manager": "gérant", "seller": "vendeur", "delivery": "livreur"},
    "en": {"owner": "owner", "manager": "manager", "seller": "seller", "delivery": "delivery person"},
}
TEXTS = {
    "fr": {
        "subject": "Vous êtes invité(e) à rejoindre {shop} sur Gnango",
        "title": "Rejoignez {shop}",
        "body": "Vous êtes invité(e) à rejoindre la boutique {shop} sur Gnango en tant que {role}.",
        "cta": "Accepter l'invitation",
        "expires": "Ce lien est valable {days} jours et ne peut servir qu'une fois.",
        "ignore": "Vous n'attendiez pas cet e-mail ? Ignorez-le : rien ne se passera.",
        "fallback": "Le bouton ne s'affiche pas ? Copiez ce lien dans votre navigateur :",
        "login": "Votre compte Gnango a été créé. Connectez-vous avec {email} et ce mot de passe temporaire :",
        "change": "Il vous sera demandé de le changer à la première connexion. Ne le partagez pas.",
    },
    "en": {
        "subject": "You are invited to join {shop} on Gnango",
        "title": "Join {shop}",
        "body": "You are invited to join the shop {shop} on Gnango as {role}.",
        "cta": "Accept the invitation",
        "expires": "This link is valid for {days} days and can be used once.",
        "ignore": "Not expecting this email? Ignore it: nothing will happen.",
        "fallback": "The button does not show? Copy this link into your browser:",
        "login": "Your Gnango account has been created. Sign in with {email} and this temporary password:",
        "change": "You will be asked to change it the first time you sign in. Do not share it.",
    },
}


INK, MUTED, LINE, CANVAS = "#1B1F1D", "#5D6762", "#DDE3E0", "#F6F8F7"
BRAND, BRAND_SOFT = "#74c69d", "#e3f6ea"
FONT = "-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Helvetica,Arial,sans-serif"  # no quotes: used in '...' attributes


def render(
    shop_name: str,
    role: str,
    link: str,
    language: str,
    days: int,
    *,
    email: str = "",
    temporary_password: str | None = None,
) -> tuple[str, str, str]:
    """(subject, text, html). The HTML is table-based with inline styles so mail clients render it alike."""
    lang = language if language in TEXTS else "fr"
    t = TEXTS[lang]
    fields = {"shop": shop_name, "role": ROLES[lang].get(role, role), "days": days}
    subject, title = t["subject"].format(**fields), t["title"].format(**fields)
    body, expires = t["body"].format(**fields), t["expires"].format(**fields)
    login = t["login"].format(email=email)
    text_login = f"{login}\n{temporary_password}\n{t['change']}\n\n" if temporary_password else ""
    text = f"{body}\n\n{text_login}{t['cta']}: {link}\n\n{expires}\n{t['ignore']}\n"

    e = html.escape
    credentials = ""
    if temporary_password:
        credentials = (
            f"<tr><td style='padding:0 32px 8px;font:14px/1.6 {FONT};color:{MUTED}'>{e(login)}</td></tr>"
            f"<tr><td style='padding:0 32px 8px'><table role='presentation' cellpadding='0' cellspacing='0' width='100%'>"
            f"<tr><td align='center' style='background:{BRAND_SOFT};border:1px dashed {BRAND};border-radius:10px;"
            f"padding:14px 16px;font:600 20px/1.2 SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:1px;"
            f"color:{INK}'>{e(temporary_password)}</td></tr></table></td></tr>"
            f"<tr><td style='padding:0 32px 20px;font:12px/1.5 {FONT};color:{MUTED}'>{e(t['change'])}</td></tr>"
        )
    page = (
        "<!doctype html><html><body style='margin:0;padding:0;background:" + CANVAS + "'>"
        f"<div style='display:none;max-height:0;overflow:hidden;opacity:0'>{e(body)}</div>"
        f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='background:{CANVAS};padding:24px 12px'>"
        "<tr><td align='center'>"
        f"<table role='presentation' width='560' cellpadding='0' cellspacing='0' style='max-width:560px;width:100%;"
        f"background:#fff;border:1px solid {LINE};border-radius:16px;overflow:hidden'>"
        f"<tr><td style='background:{INK};padding:22px 32px;font:700 22px/1 {FONT};color:{BRAND};letter-spacing:.5px'>"
        "Gnango</td></tr>"
        f"<tr><td style='padding:28px 32px 8px;font:700 22px/1.3 {FONT};color:{INK}'>{e(title)}</td></tr>"
        f"<tr><td style='padding:0 32px 20px;font:15px/1.6 {FONT};color:{INK}'>{e(body)}</td></tr>"
        f"{credentials}"
        f"<tr><td align='left' style='padding:4px 32px 24px'><a href='{e(link, quote=True)}' "
        f"style='display:inline-block;background:{BRAND};color:{INK};font:700 15px/1 {FONT};text-decoration:none;"
        f"padding:14px 26px;border-radius:10px'>{e(t['cta'])}</a></td></tr>"
        f"<tr><td style='padding:0 32px 8px;font:13px/1.6 {FONT};color:{MUTED}'>{e(expires)}</td></tr>"
        f"<tr><td style='padding:0 32px 24px;font:12px/1.6 {FONT};color:{MUTED}'>{e(t['fallback'])}<br>"
        f"<a href='{e(link, quote=True)}' style='color:{MUTED};word-break:break-all'>{e(link)}</a></td></tr>"
        f"<tr><td style='border-top:1px solid {LINE};padding:16px 32px;font:12px/1.6 {FONT};color:{MUTED}'>"
        f"{e(t['ignore'])}</td></tr>"
        "</table>"
        f"<div style='font:11px/1.6 {FONT};color:{MUTED};padding:14px'>Gnango · gnango.com</div>"
        "</td></tr></table></body></html>"
    )
    return subject, text, page


PAYOUT_TEXTS = {
    "fr": {
        "subject": "Confirmez le compte d'encaissement de {shop}",
        "title": "Confirmez votre compte d'encaissement",
        "body": "Un compte d'encaissement ({provider}, {hint}) vient d'être enregistré pour la boutique {shop}. Les paiements en ligne restent coupés tant que vous ne l'avez pas confirmé.",
        "cta": "Confirmer ce compte",
        "expires": "Ce lien est valable 24 heures et ne peut servir qu'une fois.",
        "ignore": "Ce n'est pas vous ? Ignorez cet e-mail : le compte ne sera pas activé. Pensez à changer votre mot de passe.",
        "fallback": "Le bouton ne s'affiche pas ? Copiez ce lien dans votre navigateur :",
    },
    "en": {
        "subject": "Confirm the payout account of {shop}",
        "title": "Confirm your payout account",
        "body": "A payout account ({provider}, {hint}) was just saved for the shop {shop}. Online payments stay off until you confirm it.",
        "cta": "Confirm this account",
        "expires": "This link is valid for 24 hours and can be used once.",
        "ignore": "Not you? Ignore this email: the account will not be activated. Consider changing your password.",
        "fallback": "The button does not show? Copy this link into your browser:",
    },
}


def render_payout(shop_name: str, provider: str, hint: str, link: str, language: str) -> tuple[str, str, str]:
    """(subject, text, html) of the mail that asks an owner to confirm a new payout account."""
    t = PAYOUT_TEXTS[language if language in PAYOUT_TEXTS else "fr"]
    fields = {"shop": shop_name, "provider": "SPI" if provider == "spi" else "Stripe", "hint": hint}
    subject, title, body = t["subject"].format(**fields), t["title"], t["body"].format(**fields)
    text = f"{body}\n\n{t['cta']}: {link}\n\n{t['expires']}\n{t['ignore']}\n"
    e = html.escape
    page = (
        f"<!doctype html><html><body style='margin:0;padding:0;background:{CANVAS}'>"
        f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='background:{CANVAS};padding:24px 12px'>"
        "<tr><td align='center'>"
        f"<table role='presentation' width='560' cellpadding='0' cellspacing='0' style='max-width:560px;width:100%;"
        f"background:#fff;border:1px solid {LINE};border-radius:16px;overflow:hidden'>"
        f"<tr><td style='background:{INK};padding:22px 32px;font:700 22px/1 {FONT};color:{BRAND}'>Gnango</td></tr>"
        f"<tr><td style='padding:28px 32px 8px;font:700 22px/1.3 {FONT};color:{INK}'>{e(title)}</td></tr>"
        f"<tr><td style='padding:0 32px 20px;font:15px/1.6 {FONT};color:{INK}'>{e(body)}</td></tr>"
        f"<tr><td style='padding:4px 32px 24px'><a href='{e(link, quote=True)}' "
        f"style='display:inline-block;background:{BRAND};color:{INK};font:700 15px/1 {FONT};text-decoration:none;"
        f"padding:14px 26px;border-radius:10px'>{e(t['cta'])}</a></td></tr>"
        f"<tr><td style='padding:0 32px 8px;font:13px/1.6 {FONT};color:{MUTED}'>{e(t['expires'])}</td></tr>"
        f"<tr><td style='padding:0 32px 24px;font:12px/1.6 {FONT};color:{MUTED}'>{e(t['fallback'])}<br>"
        f"<a href='{e(link, quote=True)}' style='color:{MUTED};word-break:break-all'>{e(link)}</a></td></tr>"
        f"<tr><td style='border-top:1px solid {LINE};padding:16px 32px;font:12px/1.6 {FONT};color:{MUTED}'>{e(t['ignore'])}</td></tr>"
        "</table></td></tr></table></body></html>"
    )
    return subject, text, page


class SmtpInvitationMailer:
    enabled = True

    def __init__(
        self,
        *,
        host: str,
        port: int = 587,
        username: str | None = None,
        password: str | None = None,
        sender: str,
        security: str = "starttls",
    ) -> None:
        self._host, self._port, self._user, self._password = host, port, username, password
        self._sender, self._security = sender, security

    def send_invitation(
        self,
        *,
        to: str,
        shop_name: str,
        role: str,
        link: str,
        language: str,
        expires_in_days: int,
        temporary_password: str | None = None,
    ) -> None:
        subject, text, body = render(
            shop_name, role, link, language, expires_in_days, email=to, temporary_password=temporary_password
        )
        message = EmailMessage()
        _, address = parseaddr(self._sender)
        message["From"] = formataddr(("Gnango", address))
        message["To"] = to
        message["Subject"] = subject
        message["Date"] = formatdate(localtime=False)  # without them, spam filters score the message down
        message["Message-ID"] = make_msgid(domain=address.rpartition("@")[2] or None)
        message["Auto-Submitted"] = "auto-generated"
        message.set_content(text)
        message.add_alternative(body, subtype="html")
        try:
            self._deliver(message)
        except (OSError, smtplib.SMTPException):
            # the invitation exists and its link was returned to the inviter: a mail failure must not hide that
            log.exception("invitation email not sent")

    def send_payout_confirmation(
        self, *, to: str, shop_name: str, provider: str, hint: str, link: str, language: str
    ) -> None:
        subject, text, body = render_payout(shop_name, provider, hint, link, language)
        message = EmailMessage()
        _, address = parseaddr(self._sender)
        message["From"] = formataddr(("Gnango", address))
        message["To"] = to
        message["Subject"] = subject
        message["Date"] = formatdate(localtime=False)
        message["Message-ID"] = make_msgid(domain=address.rpartition("@")[2] or None)
        message["Auto-Submitted"] = "auto-generated"
        message.set_content(text)
        message.add_alternative(body, subtype="html")
        try:
            self._deliver(message)
        except (OSError, smtplib.SMTPException):
            log.exception("payout confirmation email not sent")

    def _deliver(self, message: EmailMessage) -> None:
        if self._security == "ssl":
            smtp: smtplib.SMTP = smtplib.SMTP_SSL(self._host, self._port, timeout=15)
        else:
            smtp = smtplib.SMTP(self._host, self._port, timeout=15)
        with smtp:
            if self._security == "starttls":
                smtp.starttls()
            if self._user:
                smtp.login(self._user, self._password or "")
            smtp.send_message(message)


class NoMailer:
    """No SMTP server configured: the invitation link is only returned by the API."""

    enabled = False

    def send_invitation(
        self,
        *,
        to: str,
        shop_name: str,
        role: str,
        link: str,
        language: str,
        expires_in_days: int,
        temporary_password: str | None = None,
    ) -> None:
        log.warning("invitation email not sent: SMTP is not configured")

    def send_payout_confirmation(
        self, *, to: str, shop_name: str, provider: str, hint: str, link: str, language: str
    ) -> None:
        log.warning("payout confirmation email not sent: SMTP is not configured")

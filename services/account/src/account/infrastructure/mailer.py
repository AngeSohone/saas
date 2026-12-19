# ruff: noqa: E501
"""Invitation emails over SMTP (any provider: OVH, Brevo, SES, Postmark, Resend… or Mailpit in dev)."""

from __future__ import annotations

import html
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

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
    },
    "en": {
        "subject": "You are invited to join {shop} on Gnango",
        "title": "Join {shop}",
        "body": "You are invited to join the shop {shop} on Gnango as {role}.",
        "cta": "Accept the invitation",
        "expires": "This link is valid for {days} days and can be used once.",
        "ignore": "Not expecting this email? Ignore it: nothing will happen.",
    },
}


def render(shop_name: str, role: str, link: str, language: str, days: int) -> tuple[str, str, str]:
    """(subject, text, html)."""
    lang = language if language in TEXTS else "fr"
    t = TEXTS[lang]
    fields = {"shop": shop_name, "role": ROLES[lang].get(role, role), "days": days}
    subject, title = t["subject"].format(**fields), t["title"].format(**fields)
    body, expires = t["body"].format(**fields), t["expires"].format(**fields)
    text = f"{body}\n\n{t['cta']}: {link}\n\n{expires}\n{t['ignore']}\n"
    e = html.escape
    page = (
        "<div style='font-family:Arial,sans-serif;max-width:520px;margin:auto;color:#1f2933'>"
        f"<h2 style='margin:0 0 8px'>{e(title)}</h2><p>{e(body)}</p>"
        f"<p><a href='{e(link, quote=True)}' style='background:#1f6f5c;color:#fff;padding:10px 16px;border-radius:6px;text-decoration:none'>{e(t['cta'])}</a></p>"
        f"<p style='color:#555'>{e(expires)}</p><p style='color:#777;font-size:12px'>{e(t['ignore'])}</p></div>"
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
        self, *, to: str, shop_name: str, role: str, link: str, language: str, expires_in_days: int
    ) -> None:
        subject, text, body = render(shop_name, role, link, language, expires_in_days)
        message = EmailMessage()
        _, address = parseaddr(self._sender)
        message["From"] = formataddr(("Gnango", address))
        message["To"] = to
        message["Subject"] = subject
        message.set_content(text)
        message.add_alternative(body, subtype="html")
        try:
            self._deliver(message)
        except (OSError, smtplib.SMTPException):
            # the invitation exists and its link was returned to the inviter: a mail failure must not hide that
            log.exception("invitation email not sent")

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
        self, *, to: str, shop_name: str, role: str, link: str, language: str, expires_in_days: int
    ) -> None:
        log.warning("invitation email not sent: SMTP is not configured")

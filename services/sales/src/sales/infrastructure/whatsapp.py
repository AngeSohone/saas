"""WhatsApp Business Cloud API: the opt-in request (a Meta-approved template) and its answers.

Only the opt-in request is sent here, from Gnango's own WhatsApp Business number: a template message with a
Yes and a No quick-reply button. The customer's answer (or a later STOP) arrives on a signed webhook
(`/public/webhooks/whatsapp`). Nothing is sent to a customer who has not said yes. The template to submit to
Meta is in docs/integrations/whatsapp-consent-template.md.

Every name below follows Meta's documented Cloud API; confirm them against the current version when the
account is set up. Not tested against Meta.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpx
from gnango_web.errors import UpstreamError

log = logging.getLogger(__name__)
TIMEOUT = httpx.Timeout(15.0)
SIGNATURE_HEADER = "x-hub-signature-256"
YES, NO = "OPTIN_YES", "OPTIN_NO"
STOP_WORDS = frozenset(
    {"stop", "arret", "arrêt", "arrêter", "arreter", "désabonner", "desabonner", "unsubscribe"}
)


class CloudApiMessenger:
    def __init__(
        self,
        *,
        phone_number_id: str,
        access_token: str,
        template: str,
        news_template: str = "gnango_news",
        api_url: str = "https://graph.facebook.com/v21.0",
        client: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._number, self._token, self._template = phone_number_id, access_token, template
        self._news_template = news_template
        self._api = api_url.rstrip("/")
        self._client = client or (lambda: httpx.Client(timeout=TIMEOUT))

    def send_optin(self, *, phone: str, shop_name: str, customer_id: UUID, language: str) -> str:
        def button(index: int, answer: str) -> dict[str, Any]:
            return {
                "type": "button",
                "sub_type": "quick_reply",
                "index": str(index),
                "parameters": [{"type": "payload", "payload": f"{answer}:{customer_id}"}],
            }

        body = {
            "messaging_product": "whatsapp",
            "to": phone.lstrip("+"),
            "type": "template",
            "template": {
                "name": self._template,
                "language": {"code": language},
                "components": [
                    {"type": "body", "parameters": [{"type": "text", "text": shop_name[:60]}]},
                    button(0, YES),
                    button(1, NO),
                ],
            },
        }
        return self._post(body, "the opt-in message")

    def send_news(self, *, phone: str, shop_name: str, product_name: str, link: str, language: str) -> str:
        """The shop's announcement of a product, to a customer who said yes: shop, product and link."""
        text = lambda value: {"type": "text", "text": value}  # noqa: E731
        body = {
            "messaging_product": "whatsapp",
            "to": phone.lstrip("+"),
            "type": "template",
            "template": {
                "name": self._news_template,
                "language": {"code": language},
                "components": [
                    {
                        "type": "body",
                        "parameters": [text(shop_name[:60]), text(product_name[:120]), text(link)],
                    }
                ],
            },
        }
        return self._post(body, "the news message")

    def _post(self, body: dict[str, Any], what: str) -> str:
        try:
            with self._client() as http:
                response = http.post(
                    f"{self._api}/{self._number}/messages",
                    json=body,
                    headers={"Authorization": f"Bearer {self._token}"},
                )
        except httpx.HTTPError as e:
            log.warning("whatsapp unreachable: %s", e)
            raise UpstreamError("WhatsApp is unreachable: try again", code="WHATSAPP_ERROR") from e
        data = _json(response)
        messages = data.get("messages")
        if response.status_code >= 400 or not (
            isinstance(messages, list) and messages and messages[0].get("id")
        ):
            message = str((data.get("error") or {}).get("message") or f"HTTP {response.status_code}")[:200]
            log.warning("whatsapp refused %s: %s", what, message)
            raise UpstreamError("WhatsApp refused the message", code="WHATSAPP_ERROR")
        return str(messages[0]["id"])


class SandboxMessenger:
    """Dev: nothing leaves the machine; the sent requests are kept for the tests and the logs."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send_optin(self, *, phone: str, shop_name: str, customer_id: UUID, language: str) -> str:
        self.sent.append(
            {"phone": phone, "shop_name": shop_name, "customer_id": str(customer_id), "language": language}
        )
        log.info("sandbox whatsapp opt-in to %s for %s", phone[-4:].rjust(len(phone), "*"), shop_name)
        return f"sandbox-{len(self.sent)}"

    def send_news(self, *, phone: str, shop_name: str, product_name: str, link: str, language: str) -> str:
        self.sent.append(
            {"kind": "news", "phone": phone, "shop_name": shop_name, "product": product_name, "link": link}
        )
        log.info("sandbox whatsapp news to %s: %s", phone[-4:].rjust(len(phone), "*"), product_name)
        return f"sandbox-{len(self.sent)}"


class NoMessenger:
    def send_optin(self, *, phone: str, shop_name: str, customer_id: UUID, language: str) -> str:
        raise UpstreamError("WhatsApp messages are not set up yet", code="WHATSAPP_UNAVAILABLE")

    def send_news(self, *, phone: str, shop_name: str, product_name: str, link: str, language: str) -> str:
        raise UpstreamError("WhatsApp messages are not set up yet", code="WHATSAPP_UNAVAILABLE")


def verify_signature(payload: bytes, header: str, app_secret: str) -> bool:
    """`X-Hub-Signature-256: sha256=<hex hmac of the raw body with the app secret>`."""
    expected = hmac.new(app_secret.encode(), payload, hashlib.sha256).hexdigest()
    given = header.strip().removeprefix("sha256=").lower()
    return bool(given) and hmac.compare_digest(expected, given)


def parse_replies(body: dict[str, Any]) -> list[dict[str, Any]]:
    """The customers' answers in a webhook body, as `{phone, answer: yes|no|stop, customer_id|None}`.
    Button answers carry the customer id we put in the payload; a free-text STOP does not."""
    out: list[dict[str, Any]] = []
    for entry in body.get("entry") or []:
        for change in (entry or {}).get("changes") or []:
            for message in ((change or {}).get("value") or {}).get("messages") or []:
                phone = str(message.get("from") or "")
                if not phone:
                    continue
                if message.get("type") == "button":
                    answer, _, ident = str((message.get("button") or {}).get("payload") or "").partition(":")
                    if answer in (YES, NO):
                        out.append(
                            {
                                "phone": "+" + phone,
                                "answer": "yes" if answer == YES else "no",
                                "customer_id": ident,
                            }
                        )
                elif message.get("type") == "text":
                    text = str((message.get("text") or {}).get("body") or "").strip().lower()
                    if text in STOP_WORDS:
                        out.append({"phone": "+" + phone, "answer": "stop", "customer_id": None})
    return out


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}

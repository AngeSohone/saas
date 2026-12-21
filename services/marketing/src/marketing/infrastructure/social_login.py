"""Sign in with Facebook (Meta) and TikTok Shop: which catalogue / shop does the person administer?

For Facebook the sign-in token is exchanged for a long-lived one that publishes for that shop (the
application seals it; it is never returned). TikTok keeps nothing for now.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import httpx

from marketing.application.ports import (
    SHARE_MANUAL,
    SHARE_NOT_NEEDED,
    SHARED,
    LongLivedToken,
    SocialLoginFailed,
    SocialOption,
    SocialSession,
)

log = logging.getLogger(__name__)
TIMEOUT = httpx.Timeout(15.0)

#: a Meta catalogue feeds both the Facebook/Instagram shop and the WhatsApp Business catalogue
META_CHANNELS = ("facebook", "whatsapp")


class SandboxSocialLogin:
    """Dev only: the network's consent screen is skipped; the 'signed-in person' administers two fake
    accounts. Nothing leaves the machine."""

    def __init__(self, provider: str, web_url: str) -> None:
        self._provider = provider

    def authorize_url(self, *, state: str, redirect_uri: str) -> str:
        return f"{redirect_uri}?{urlencode({'code': 'sandbox', 'state': state})}"

    def share(self, *, grant: str, account_id: str) -> str:
        return SHARE_NOT_NEEDED if self._provider == "tiktok" else SHARED

    def long_lived_token(self, *, grant: str, now: datetime) -> LongLivedToken | None:
        if self._provider in ("tiktok", "meta_pages"):
            return None
        return LongLivedToken("sandbox-long-lived-token-0000", now + timedelta(days=60))

    def accounts(self, *, code: str, redirect_uri: str) -> SocialSession:
        if code != "sandbox":
            raise SocialLoginFailed("unknown sandbox code")
        if self._provider == "meta_pages":
            pages = {
                "page-1": {"t": "sandbox-page-token", "n": "Awa Wax (sandbox)", "ig": "ig-1", "in": "awa_wax"}
            }
            return SocialSession(
                [SocialOption("page-1", "Awa Wax (sandbox)", "Instagram @awa_wax", ("facebook",))],
                grant=json.dumps(pages),
            )
        if self._provider == "tiktok":
            return SocialSession(
                [
                    SocialOption("7495-awa_ci", "Awa Wax (sandbox)", "TikTok Shop · CI", ("tiktok",)),
                    SocialOption("7496-awa_sn", "Awa Wax Dakar (sandbox)", "TikTok Shop · SN", ("tiktok",)),
                ]
            )
        return SocialSession(
            [
                SocialOption("1234567890", "Awa Wax catalogue (sandbox)", "Business: Awa Wax", META_CHANNELS),
                SocialOption(
                    "2234567890", "Awa Boutique catalogue (sandbox)", "Business: Awa Wax", META_CHANNELS
                ),
            ],
            grant="sandbox",
        )


class MetaLogin:
    """Facebook Login: the catalogues of the businesses the person is a member of.

    Needs a Meta app with Facebook Login and the permissions `catalog_management` and `business_management`
    (app review), and `{WEB_APP_URL}/connect/callback` listed as a valid OAuth redirect URI.
    """

    def __init__(self, app_id: str, app_secret: str, version: str, business_id: str | None = None) -> None:
        self._id, self._secret, self._version = app_id, app_secret, version
        self._business = business_id  # Gnango's own Business Manager, the partner catalogues are shared with

    def long_lived_token(self, *, grant: str, now: datetime) -> LongLivedToken | None:
        """Facebook's token exchange: a short sign-in token, or a long one still valid (renewal), becomes a
        token that lasts about 60 days. Never raises: a refusal is None."""
        if not grant:
            return None
        try:
            with httpx.Client(timeout=TIMEOUT) as client:
                answer = self._get(
                    client,
                    "oauth/access_token",
                    grant_type="fb_exchange_token",
                    client_id=self._id,
                    client_secret=self._secret,
                    fb_exchange_token=grant,
                )
            seconds = int(answer.get("expires_in") or 60 * 86400)
            return LongLivedToken(str(answer["access_token"]), now + timedelta(seconds=seconds))
        except (httpx.HTTPError, SocialLoginFailed, KeyError, ValueError):
            log.warning("Facebook refused the long-lived token exchange")
            return None

    def share(self, *, grant: str, account_id: str) -> str:
        """Add Gnango's Business Manager as a partner of the catalogue, with the owner's own token (they must
        be allowed to manage it). Any refusal leaves the manual step to the owner."""
        if not self._business or not grant:
            return SHARE_MANUAL
        try:
            with httpx.Client(timeout=TIMEOUT) as client:
                response = client.post(
                    f"https://graph.facebook.com/{self._version}/{account_id}/agencies",
                    data={
                        "business": self._business,
                        "permitted_tasks": '["MANAGE"]',
                        "access_token": grant,
                    },
                )
        except httpx.HTTPError:
            log.warning("sharing catalogue %s with Gnango: Facebook unreachable", account_id)
            return SHARE_MANUAL
        if response.status_code >= 400:
            log.warning("sharing catalogue %s refused: %s", account_id, _meta_error(response))
            return SHARE_MANUAL
        return SHARED

    def authorize_url(self, *, state: str, redirect_uri: str) -> str:
        query = urlencode(
            {
                "client_id": self._id,
                "redirect_uri": redirect_uri,
                "state": state,
                "response_type": "code",
                "scope": "catalog_management,business_management",
            }
        )
        return f"https://www.facebook.com/{self._version}/dialog/oauth?{query}"

    def _get(self, client: httpx.Client, path: str, **params: Any) -> dict[str, Any]:
        response = client.get(f"https://graph.facebook.com/{self._version}/{path}", params=params)
        if response.status_code >= 400:
            raise SocialLoginFailed(_meta_error(response))
        return response.json()  # type: ignore[no-any-return]

    def accounts(self, *, code: str, redirect_uri: str) -> SocialSession:
        try:
            with httpx.Client(timeout=TIMEOUT) as client:
                token = self._get(
                    client,
                    "oauth/access_token",
                    client_id=self._id,
                    client_secret=self._secret,
                    redirect_uri=redirect_uri,
                    code=code,
                )["access_token"]
                options: dict[str, SocialOption] = {}
                businesses = self._get(client, "me/businesses", fields="id,name", access_token=token)
                for business in businesses.get("data", []):
                    for edge in ("owned_product_catalogs", "client_product_catalogs"):
                        found = self._get(
                            client, f"{business['id']}/{edge}", fields="id,name", access_token=token
                        )
                        for catalog in found.get("data", []):
                            options.setdefault(
                                catalog["id"],
                                SocialOption(
                                    catalog["id"],
                                    catalog.get("name") or catalog["id"],
                                    f"Business: {business.get('name', business['id'])}",
                                    META_CHANNELS,
                                ),
                            )
        except httpx.HTTPError as e:
            raise SocialLoginFailed("Facebook could not be reached") from e
        except KeyError as e:
            raise SocialLoginFailed("unexpected answer from Facebook") from e
        return SocialSession(list(options.values()), grant=token)


class MetaPagesLogin(MetaLogin):
    """Facebook Login for the owner's own Page and Instagram account: post and answer comments.

    Needs the permissions `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`,
    `pages_manage_engagement`, `instagram_basic`, `instagram_content_publish`, `instagram_manage_comments`
    (app review). The Page tokens read here come from a long-lived user token, so they do not expire.
    """

    def authorize_url(self, *, state: str, redirect_uri: str) -> str:
        query = urlencode(
            {
                "client_id": self._id,
                "redirect_uri": redirect_uri,
                "state": state,
                "response_type": "code",
                "scope": PAGE_SCOPES,
            }
        )
        return f"https://www.facebook.com/{self._version}/dialog/oauth?{query}"

    def share(self, *, grant: str, account_id: str) -> str:
        return SHARE_NOT_NEEDED

    def long_lived_token(self, *, grant: str, now: datetime) -> LongLivedToken | None:
        return None

    def accounts(self, *, code: str, redirect_uri: str) -> SocialSession:
        try:
            with httpx.Client(timeout=TIMEOUT) as client:
                short = self._get(
                    client,
                    "oauth/access_token",
                    client_id=self._id,
                    client_secret=self._secret,
                    redirect_uri=redirect_uri,
                    code=code,
                )["access_token"]
                long = self._get(
                    client,
                    "oauth/access_token",
                    grant_type="fb_exchange_token",
                    client_id=self._id,
                    client_secret=self._secret,
                    fb_exchange_token=short,
                )["access_token"]
                found = self._get(
                    client,
                    "me/accounts",
                    access_token=long,
                    limit=50,
                    fields="id,name,access_token,instagram_business_account{id,username}",
                )
        except httpx.HTTPError as e:
            raise SocialLoginFailed("Facebook could not be reached") from e
        except KeyError as e:
            raise SocialLoginFailed("unexpected answer from Facebook") from e
        options, pages = [], {}
        for page in found.get("data", []):
            if not page.get("access_token"):
                continue
            ig = page.get("instagram_business_account") or {}
            options.append(
                SocialOption(
                    str(page["id"]),
                    str(page.get("name") or page["id"]),
                    f"Instagram @{ig['username']}" if ig.get("username") else "Facebook uniquement",
                    ("facebook",),
                )
            )
            pages[str(page["id"])] = {
                "t": page["access_token"],
                "n": page.get("name") or "",
                "ig": ig.get("id") or "",
                "in": ig.get("username") or "",
            }
        return SocialSession(options, grant=json.dumps(pages))


PAGE_SCOPES = (
    "pages_show_list,pages_read_engagement,pages_manage_posts,pages_manage_engagement,"
    "instagram_basic,instagram_content_publish,instagram_manage_comments"
)


def _meta_error(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"]["message"])[:200]
    except (ValueError, KeyError, TypeError):
        return f"HTTP {response.status_code}"


def _bundle(data: dict[str, Any]) -> str:
    """The seller's access and refresh tokens (and when they end, unix seconds), as one sealed value."""
    return json.dumps(
        {
            "a": data["access_token"],
            "r": data.get("refresh_token", ""),
            "ae": data.get("access_token_expire_in", 0),
            "re": data.get("refresh_token_expire_in", 0),
        }
    )


class TikTokShopLogin:
    """TikTok Shop seller authorisation: the shops the seller authorised for Gnango's TikTok Shop app.

    Needs a TikTok Shop Partner app (`app_key`, `app_secret`, `service_id`) whose redirect URL is
    `{WEB_APP_URL}/connect/callback`.
    """

    def __init__(
        self,
        app_key: str,
        app_secret: str,
        service_id: str,
        *,
        auth_base_url: str = "https://auth.tiktok-shops.com",
        api_base_url: str = "https://open-api.tiktokglobalshop.com",
        authorize_base_url: str = "https://services.tiktokshop.com",
    ) -> None:
        self._key, self._secret, self._service = app_key, app_secret, service_id
        self._auth, self._api, self._authorize = auth_base_url, api_base_url, authorize_base_url

    def authorize_url(self, *, state: str, redirect_uri: str) -> str:
        # the redirect URL is the one registered in TikTok Shop Partner Center, not a request parameter
        return f"{self._authorize}/open/authorize?{urlencode({'service_id': self._service, 'state': state})}"

    def _sign(self, path: str, params: dict[str, str]) -> str:
        """TikTok Shop open-platform signature: HMAC-SHA256 over secret + path + sorted params + secret."""
        base = "".join(f"{k}{v}" for k, v in sorted(params.items()) if k not in ("sign", "access_token"))
        message = f"{self._secret}{path}{base}{self._secret}"
        return hmac.new(self._secret.encode(), message.encode(), hashlib.sha256).hexdigest()

    def long_lived_token(self, *, grant: str, now: datetime) -> LongLivedToken | None:
        """The seller's tokens, kept sealed to publish for the shop. Given a bundle whose access token is
        about to end, the refresh token gets a new one. None when TikTok refuses (the owner reconnects)."""
        try:
            current = json.loads(grant)
            if float(current.get("ae", 0)) > now.timestamp() + 3 * 86400:  # just issued: nothing to refresh
                return LongLivedToken(grant, datetime.fromtimestamp(float(current["ae"]), UTC))
            with httpx.Client(timeout=TIMEOUT) as client:
                issued = client.get(
                    f"{self._auth}/api/v2/token/refresh",
                    params={
                        "app_key": self._key,
                        "app_secret": self._secret,
                        "refresh_token": current["r"],
                        "grant_type": "refresh_token",
                    },
                )
                body = issued.json()
            if issued.status_code >= 400 or body.get("code") not in (0, None):
                return None
            fresh = _bundle(body["data"])
            return LongLivedToken(fresh, datetime.fromtimestamp(float(json.loads(fresh)["ae"]), UTC))
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            return None

    def share(self, *, grant: str, account_id: str) -> str:
        return SHARE_NOT_NEEDED  # the seller's authorisation of Gnango's app already covers publishing

    def accounts(self, *, code: str, redirect_uri: str) -> SocialSession:
        try:
            with httpx.Client(timeout=TIMEOUT) as client:
                issued = client.get(
                    f"{self._auth}/api/v2/token/get",
                    params={
                        "app_key": self._key,
                        "app_secret": self._secret,
                        "auth_code": code,
                        "grant_type": "authorized_code",
                    },
                )
                body = issued.json()
                if issued.status_code >= 400 or body.get("code") not in (0, None):
                    raise SocialLoginFailed(str(body.get("message") or f"HTTP {issued.status_code}")[:200])
                data = body["data"]
                token = data["access_token"]

                path = "/authorization/202309/shops"
                params = {"app_key": self._key, "timestamp": str(int(time.time()))}
                params["sign"] = self._sign(path, params)
                shops = client.get(f"{self._api}{path}", params=params, headers={"x-tts-access-token": token})
                answer = shops.json()
                if shops.status_code >= 400 or answer.get("code") not in (0, None):
                    raise SocialLoginFailed(str(answer.get("message") or f"HTTP {shops.status_code}")[:200])
                return SocialSession(
                    [
                        SocialOption(
                            str(s["id"]),
                            s.get("name") or str(s["id"]),
                            f"TikTok Shop · {s.get('region', '')}".strip(" ·"),
                            ("tiktok",),
                        )
                        for s in answer.get("data", {}).get("shops", [])
                    ],
                    grant=_bundle(data),
                )
        except httpx.HTTPError as e:
            raise SocialLoginFailed("TikTok could not be reached") from e
        except (KeyError, ValueError) as e:
            raise SocialLoginFailed("unexpected answer from TikTok") from e

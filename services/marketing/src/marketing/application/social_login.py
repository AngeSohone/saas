"""The owner proves which Facebook catalogue / TikTok shop is theirs by signing in to the network.

Three steps, nothing stored in between (the state and the ticket are signed):

1. `StartSocialLogin`: a signed `state` bound to the shop, the user and the network, and the URL to open.
2. `CompleteSocialLogin`: the network sent the owner back with a `code`; the accounts they administer are
   read, and a ticket lists exactly those, so step 3 can't claim anything else.
3. `LinkFromLogin`: the owner picked one; it is linked as *proved by login*.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from gnango_kernel.errors import DomainError, VersionConflict
from gnango_kernel.permissions import Actor, Permission

from marketing.application.ports import (
    SHARE_MANUAL,
    Sealer,
    Signer,
    SocialLogin,
    SocialLoginFailed,
    SocialOption,
)
from marketing.application.use_cases import UowFactory, ensure_unclaimed
from marketing.domain.model import Channel, ShopProfile

STATE_TTL = 600  # seconds: long enough to sign in and accept permissions
TICKET_TTL = 600


class SocialLoginRefused(DomainError):
    code = "SOCIAL_LOGIN_REFUSED"


class SocialLoginUnavailable(DomainError):
    code = "SOCIAL_LOGIN_UNAVAILABLE"


def _login(logins: dict[str, SocialLogin | None], provider: str) -> SocialLogin:
    found = logins.get(provider)
    if found is None:
        raise SocialLoginUnavailable(f"sign-in with {provider} is not configured on this platform")
    return found


@dataclass(frozen=True)
class StartSocialLogin:
    logins: dict[str, SocialLogin | None]
    signer: Signer
    redirect_uri: str

    def __call__(self, actor: Actor, provider: str) -> str:
        actor.require(Permission.CHANNELS_MANAGE)
        login = _login(self.logins, provider)
        state = self.signer.sign(
            {"k": "state", "shop": str(actor.shop_id), "user": str(actor.user_id), "provider": provider},
            ttl_seconds=STATE_TTL,
        )
        return login.authorize_url(state=state, redirect_uri=self.redirect_uri)


@dataclass(frozen=True)
class LoginAccounts:
    ticket: str
    provider: str
    options: list[SocialOption]


@dataclass(frozen=True)
class CompleteSocialLogin:
    logins: dict[str, SocialLogin | None]
    signer: Signer
    sealer: Sealer
    redirect_uri: str

    def __call__(self, actor: Actor, *, code: str, state: str) -> LoginAccounts:
        actor.require(Permission.CHANNELS_MANAGE)
        claims = self.signer.verify(state)
        # the state was issued to this very person for this very shop: a code and state captured elsewhere,
        # or a link sent to someone else, is refused
        if (
            not claims
            or claims.get("k") != "state"
            or claims.get("shop") != str(actor.shop_id)
            or claims.get("user") != str(actor.user_id)
        ):
            raise SocialLoginRefused("this sign-in was not started by you for this shop, or it expired")
        provider = str(claims["provider"])
        login = _login(self.logins, provider)
        try:
            session = login.accounts(code=code, redirect_uri=self.redirect_uri)
        except SocialLoginFailed as e:
            raise SocialLoginRefused(f"{provider} refused the sign-in: {e}") from e
        options = session.options
        ticket = self.signer.sign(
            {
                "k": "ticket",
                "shop": str(actor.shop_id),
                "user": str(actor.user_id),
                "provider": provider,
                "ids": {o.id: list(o.channels) for o in options},
                # the network's user token, needed once to share the chosen catalogue with Gnango: encrypted,
                # so neither the browser nor the logs can read it, and it dies with the ticket
                "grant": self.sealer.seal(session.grant) if session.grant else "",
            },
            ttl_seconds=TICKET_TTL,
        )
        return LoginAccounts(ticket=ticket, provider=provider, options=options)


@dataclass(frozen=True)
class LinkedAccount:
    shop: ShopProfile
    sharing: str  # SHARED, SHARE_MANUAL or SHARE_NOT_NEEDED


@dataclass(frozen=True)
class LinkFromLogin:
    uow: UowFactory
    signer: Signer
    sealer: Sealer
    logins: dict[str, SocialLogin | None]

    def __call__(
        self,
        actor: Actor,
        *,
        ticket: str,
        account_id: str,
        channels: list[Channel],
        expected_version: int,
    ) -> LinkedAccount:
        actor.require(Permission.CHANNELS_MANAGE)
        claims = self.signer.verify(ticket)
        if (
            not claims
            or claims.get("k") != "ticket"
            or claims.get("shop") != str(actor.shop_id)
            or claims.get("user") != str(actor.user_id)
        ):
            raise SocialLoginRefused("this selection expired: sign in again")
        offered: dict[str, Any] = claims.get("ids") or {}
        allowed = set(offered.get(account_id, ()))
        if not channels or not {c.value for c in channels} <= allowed:
            # only what the network showed the signed-in person, for the channels it can feed
            raise SocialLoginRefused("that account was not among those you administer")
        wanted = {account_id}
        ensure_unclaimed(self.uow, actor.shop_id, wanted)
        sharing = self._share(claims, account_id)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.lock(actor.shop_id)
            if shop.version != expected_version:
                raise VersionConflict("the social accounts changed meanwhile")
            for channel in channels:
                shop.attach(channel, account_id)
            shop.version += 1
            uow.shops.upsert(shop)
            uow.commit()
            return LinkedAccount(shop, sharing)

    def _share(self, claims: dict[str, Any], account_id: str) -> str:
        """Let Gnango's business publish into the account the owner just proved is theirs."""
        login = self.logins.get(str(claims.get("provider")))
        if login is None:
            return SHARE_MANUAL
        sealed = str(claims.get("grant") or "")
        grant = self.sealer.open(sealed, ttl_seconds=TICKET_TTL) or "" if sealed else ""
        return login.share(grant=grant, account_id=account_id)


@dataclass(frozen=True)
class UnlinkChannel:
    uow: UowFactory

    def __call__(self, actor: Actor, channel: Channel, *, expected_version: int) -> ShopProfile:
        actor.require(Permission.CHANNELS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.lock(actor.shop_id)
            if shop.version != expected_version:
                raise VersionConflict("the social accounts changed meanwhile")
            shop.detach(channel)
            shop.version += 1
            uow.shops.upsert(shop)
            uow.commit()
            return shop


@dataclass(frozen=True)
class SetWhatsAppGroup:
    """Owner: the WhatsApp group (invite link) the shop tests its posts in. Not a catalogue link, so it
    does not change the version the social accounts are edited under."""

    uow: UowFactory

    def __call__(self, actor: Actor, link: str | None) -> ShopProfile:
        actor.require(Permission.CHANNELS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.lock(actor.shop_id)
            shop.set_whatsapp_group(link)
            uow.shops.upsert(shop)
            uow.commit()
            return shop


__all__ = [
    "CompleteSocialLogin",
    "LinkFromLogin",
    "LinkedAccount",
    "LoginAccounts",
    "SetWhatsAppGroup",
    "SocialLoginRefused",
    "SocialLoginUnavailable",
    "StartSocialLogin",
    "UnlinkChannel",
]

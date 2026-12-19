from datetime import UTC, datetime, timedelta

import pytest
from gnango_kernel.clock import FixedClock
from gnango_kernel.errors import AlreadyExists, PermissionDenied, VersionConflict
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Actor, Role
from marketing.application import social_login as sl
from marketing.application import use_cases as uc
from marketing.application.ports import (
    SHARE_MANUAL,
    SHARE_NOT_NEEDED,
    SHARED,
    LongLivedToken,
    SocialLoginFailed,
    SocialOption,
    SocialSession,
)
from marketing.domain.model import Channel, InvalidSocialAccount
from marketing.infrastructure.memory import InMemoryMarketingUow
from marketing.infrastructure.secrets import DEV_KEY, FernetSecretBox
from marketing.infrastructure.signing import FernetSealer, HmacSigner
from marketing.infrastructure.social_login import SandboxSocialLogin, TikTokShopLogin

NOW = datetime(2026, 12, 12, 9, tzinfo=UTC)
SHOP = new_id()
OWNER = Actor.for_role(new_id(), SHOP, Role.OWNER)
VENDOR = Actor.for_role(new_id(), SHOP, Role.VENDOR)
REDIRECT = "https://app.gnango.test/connect/callback"
SEALER = FernetSealer("test-key")
BOX = FernetSecretBox([DEV_KEY])


def link_shop(uow, signer):
    """`LinkFromLogin`, answering the shop only (the sharing outcome has its own test)."""
    link = sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))
    return lambda *a, **k: link(*a, **k).shop


class FakeNetwork:
    """What the network says the signed-in person administers; remembers the code it was given."""

    def __init__(self, *options: SocialOption) -> None:
        self.options = list(options)
        self.codes: list[str] = []
        self.shared: list[tuple[str, str]] = []
        self.share_result = SHARED
        self.long_lived: str | None = None  # the long-lived token the network would hand out, if any
        self.exchanged: list[str] = []

    def authorize_url(self, *, state, redirect_uri):
        return f"https://network.test/authorize?state={state}"

    def accounts(self, *, code, redirect_uri):
        self.codes.append(code)
        if code == "bad":
            raise SocialLoginFailed("code already used")
        return SocialSession(self.options, grant="user-token")

    def long_lived_token(self, *, grant, now):
        self.exchanged.append(grant)
        return LongLivedToken(self.long_lived, now + timedelta(days=60)) if self.long_lived else None

    def share(self, *, grant, account_id):
        self.shared.append((grant, account_id))
        return self.share_result


META = FakeNetwork(
    SocialOption("555", "Awa Wax", "Business: Awa", ("facebook", "whatsapp")),
    SocialOption("777", "Awa Boutique", "Business: Awa", ("facebook", "whatsapp")),
)
LOGINS = {
    "meta": META,
    "tiktok": FakeNetwork(SocialOption("t-1", "Awa TikTok", "TikTok Shop · CI", ("tiktok",))),
}


class MovableClock(FixedClock):
    def set(self, at: datetime) -> None:
        self._at = at


@pytest.fixture
def clock():
    return MovableClock(NOW)


@pytest.fixture
def signer(clock):
    return HmacSigner("test-key", clock)


@pytest.fixture
def uow():
    box = InMemoryMarketingUow()
    uc.OnShopChanged(box)(
        {
            "id": str(new_id()),
            "type": "account.shop.created.v1",
            "shopid": str(SHOP),
            "subject": str(SHOP),
            "data": {"name": "Boutique Awa", "currency": "XOF"},
        }
    )
    return box


def sign_in(signer, actor=OWNER, provider="meta", code="the-code"):
    """The three steps up to the choice: (accounts shown, ticket)."""
    url = sl.StartSocialLogin(LOGINS, signer, REDIRECT)(actor, provider)
    state = url.split("state=")[1]
    shown = sl.CompleteSocialLogin(LOGINS, signer, SEALER, REDIRECT)(actor, code=code, state=state)
    return shown


def test_the_owner_signs_in_chooses_a_catalogue_and_it_is_linked_as_proved(uow, signer):
    shown = sign_in(signer)
    assert [o.id for o in shown.options] == ["555", "777"]
    assert META.codes[-1] == "the-code"
    version = uc.GetOwnChannels(uow)(OWNER).version

    linked = link_shop(uow, signer)(
        OWNER,
        ticket=shown.ticket,
        account_id="555",
        channels=[Channel.FACEBOOK, Channel.WHATSAPP],  # one Meta catalogue feeds both
        expected_version=version,
    )
    assert (linked.facebook_catalog_id, linked.whatsapp_catalog_id) == ("555", "555")
    assert linked.login_verified == {"facebook", "whatsapp"} and linked.tiktok_shop_id is None
    assert linked.version == version + 1


def test_only_an_account_the_network_showed_can_be_linked(uow, signer):
    shown = sign_in(signer)
    for account_id, channels in (("999", [Channel.FACEBOOK]), ("555", [Channel.TIKTOK]), ("555", [])):
        with pytest.raises(sl.SocialLoginRefused):  # someone else's catalogue, a wrong channel, nothing
            sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))(
                OWNER, ticket=shown.ticket, account_id=account_id, channels=channels, expected_version=1
            )


def test_the_state_and_the_ticket_only_work_for_the_person_and_shop_they_were_issued_to(uow, signer):
    url = sl.StartSocialLogin(LOGINS, signer, REDIRECT)(OWNER, "meta")
    state = url.split("state=")[1]
    other_owner = Actor.for_role(new_id(), SHOP, Role.OWNER)  # a link forwarded to another person
    other_shop = Actor.for_role(OWNER.user_id, new_id(), Role.OWNER)
    complete = sl.CompleteSocialLogin(LOGINS, signer, SEALER, REDIRECT)
    for actor in (other_owner, other_shop):
        with pytest.raises(sl.SocialLoginRefused):
            complete(actor, code="c", state=state)
    ticket = complete(OWNER, code="c", state=state).ticket
    with pytest.raises(sl.SocialLoginRefused):
        sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))(
            other_owner, ticket=ticket, account_id="555", channels=[Channel.FACEBOOK], expected_version=1
        )


def test_forged_tampered_and_expired_values_are_refused(uow, signer, clock):
    complete = sl.CompleteSocialLogin(LOGINS, signer, SEALER, REDIRECT)
    for state in ("", "garbage", "a.b", signer.sign({"k": "state"}, ttl_seconds=60) + "x"):
        with pytest.raises(sl.SocialLoginRefused):
            complete(OWNER, code="c", state=state)
    forged = HmacSigner("another-key", clock).sign(
        {"k": "state", "shop": str(SHOP), "user": str(OWNER.user_id), "provider": "meta"}, ttl_seconds=60
    )
    with pytest.raises(sl.SocialLoginRefused):
        complete(OWNER, code="c", state=forged)
    url = sl.StartSocialLogin(LOGINS, signer, REDIRECT)(OWNER, "meta")
    clock.set(NOW + timedelta(seconds=sl.STATE_TTL + 1))  # took too long
    with pytest.raises(sl.SocialLoginRefused):
        complete(OWNER, code="c", state=url.split("state=")[1])


def test_a_ticket_is_not_a_state_and_the_reverse(uow, signer):
    shown = sign_in(signer)
    with pytest.raises(sl.SocialLoginRefused):
        sl.CompleteSocialLogin(LOGINS, signer, SEALER, REDIRECT)(OWNER, code="c", state=shown.ticket)
    state = sl.StartSocialLogin(LOGINS, signer, REDIRECT)(OWNER, "meta").split("state=")[1]
    with pytest.raises(sl.SocialLoginRefused):
        sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))(
            OWNER, ticket=state, account_id="555", channels=[Channel.FACEBOOK], expected_version=1
        )


def test_the_network_refusing_the_code_is_a_clean_error(signer):
    with pytest.raises(sl.SocialLoginRefused, match="code already used"):
        sign_in(signer, code="bad")


def test_vendors_cannot_sign_in_to_link_and_an_unconfigured_network_is_reported(uow, signer):
    with pytest.raises(PermissionDenied):
        sl.StartSocialLogin(LOGINS, signer, REDIRECT)(VENDOR, "meta")
    with pytest.raises(sl.SocialLoginUnavailable):
        sl.StartSocialLogin({"meta": None}, signer, REDIRECT)(OWNER, "meta")


def test_an_account_belongs_to_one_gnango_shop_even_when_proved_by_login(uow, signer):
    shown = sign_in(signer)
    sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))(
        OWNER, ticket=shown.ticket, account_id="555", channels=[Channel.FACEBOOK], expected_version=1
    )
    other = Actor.for_role(new_id(), new_id(), Role.OWNER)
    with pytest.raises(AlreadyExists) as refused:  # the same person administers it, but it is taken
        sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))(
            other,
            ticket=sign_in(signer, actor=other).ticket,
            account_id="555",
            channels=[Channel.FACEBOOK],
            expected_version=1,
        )
    assert refused.value.code == "SOCIAL_ACCOUNT_TAKEN"


def test_stale_forms_are_refused_and_unlinking_clears_the_proof(uow, signer):
    shown = sign_in(signer)
    version = uc.GetOwnChannels(uow)(OWNER).version
    with pytest.raises(VersionConflict):
        sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))(
            OWNER,
            ticket=shown.ticket,
            account_id="555",
            channels=[Channel.FACEBOOK],
            expected_version=version + 5,
        )
    linked = link_shop(uow, signer)(
        OWNER, ticket=shown.ticket, account_id="555", channels=[Channel.FACEBOOK], expected_version=version
    )
    removed = sl.UnlinkChannel(uow)(OWNER, Channel.FACEBOOK, expected_version=linked.version)
    assert removed.facebook_catalog_id is None and removed.login_verified == frozenset()
    with pytest.raises(PermissionDenied):
        sl.UnlinkChannel(uow)(VENDOR, Channel.FACEBOOK, expected_version=1)


def test_an_admin_relink_drops_the_proof_of_a_changed_channel_only(uow, signer):
    shown = sign_in(signer)
    sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))(
        OWNER,
        ticket=shown.ticket,
        account_id="555",
        channels=[Channel.FACEBOOK, Channel.WHATSAPP],
        expected_version=1,
    )
    admin = uc.Operator(new_id(), True)
    after = uc.LinkShopChannels(uow)(
        admin, SHOP, facebook_catalog_id="555", whatsapp_catalog_id="888", tiktok_shop_id=None
    )
    assert after.login_verified == {"facebook"}  # whatsapp now points elsewhere: set by support, not proved


def test_ids_that_cannot_be_real_are_refused_by_the_admin_form(uow):
    with pytest.raises(InvalidSocialAccount):
        uc.LinkShopChannels(uow)(
            uc.Operator(new_id(), True),
            SHOP,
            facebook_catalog_id="https://business.facebook.com/commerce/catalogs/123",
            whatsapp_catalog_id=None,
            tiktok_shop_id=None,
        )


def test_the_dev_sandbox_network_needs_no_secrets():
    login = SandboxSocialLogin("tiktok", "http://web")
    url = login.authorize_url(state="s1", redirect_uri=REDIRECT)
    assert url == f"{REDIRECT}?code=sandbox&state=s1"
    assert [o.channels for o in login.accounts(code="sandbox", redirect_uri=REDIRECT).options] == [
        ("tiktok",)
    ] * 2
    with pytest.raises(SocialLoginFailed):
        login.accounts(code="other", redirect_uri=REDIRECT)


def test_the_tiktok_request_signature_is_deterministic_and_covers_every_parameter():
    login = TikTokShopLogin("key", "secret", "svc")
    base = {"app_key": "key", "timestamp": "1700000000"}
    sign = login._sign("/authorization/202309/shops", base)
    assert sign == login._sign("/authorization/202309/shops", dict(reversed(list(base.items()))))
    assert sign != login._sign("/authorization/202309/shops", base | {"timestamp": "1700000001"})
    assert sign != login._sign("/other", base)
    assert sign == login._sign(
        "/authorization/202309/shops", base | {"sign": "x", "access_token": "t"}
    )  # excluded


def test_linking_a_catalogue_shares_it_with_gnango_using_the_owners_sealed_token(uow, signer):
    META.shared.clear()
    shown = sign_in(signer)
    assert "user-token" not in shown.ticket  # the browser never holds the token in the clear
    linked = sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))(
        OWNER,
        ticket=shown.ticket,
        account_id="777",
        channels=[Channel.FACEBOOK, Channel.WHATSAPP],
        expected_version=1,
    )
    assert linked.sharing == SHARED
    assert META.shared == [("user-token", "777")]  # only the catalogue they picked


def test_a_refused_share_still_links_and_tells_the_owner_to_do_it_by_hand(uow, signer):
    META.share_result = SHARE_MANUAL
    try:
        shown = sign_in(signer)
        linked = sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))(
            OWNER, ticket=shown.ticket, account_id="555", channels=[Channel.FACEBOOK], expected_version=1
        )
    finally:
        META.share_result = SHARED
    assert linked.sharing == SHARE_MANUAL and linked.shop.facebook_catalog_id == "555"


def test_the_owners_sign_in_gives_the_shop_its_own_sealed_token_and_nothing_is_shared(uow, signer):
    META.long_lived, META.shared = "EAAlong-lived-token-9876", []
    try:
        shown = sign_in(signer)
        linked = sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, FixedClock(NOW))(
            OWNER,
            ticket=shown.ticket,
            account_id="555",
            channels=[Channel.FACEBOOK, Channel.WHATSAPP],
            expected_version=1,
        )
    finally:
        META.long_lived = None
    shop = linked.shop
    assert linked.sharing == SHARE_NOT_NEEDED and META.shared == []  # the shop's token publishes
    assert META.exchanged[-1] == "user-token"  # the short sign-in token is what was exchanged
    assert shop.meta_token_hint == "…9876" and shop.meta_token_expires_at == NOW + timedelta(days=60)
    assert shop.meta_token_sealed and "EAAlong" not in shop.meta_token_sealed
    assert BOX.open(shop.meta_token_sealed) == "EAAlong-lived-token-9876"
    assert shop.meta_token_usable(NOW) and not shop.meta_token_usable(NOW + timedelta(days=61))
    # unlinking both Meta channels removes the token too
    sl.UnlinkChannel(uow)(OWNER, Channel.FACEBOOK, expected_version=shop.version)
    after = sl.UnlinkChannel(uow)(OWNER, Channel.WHATSAPP, expected_version=shop.version + 1)
    assert after.meta_token_sealed is None and after.meta_token_expires_at is None


def test_tokens_ending_within_ten_days_are_renewed_and_the_others_left_alone(uow, signer, clock):
    META.long_lived = "EAAfirst-long-lived-0001"
    try:
        shown = sign_in(signer)
        sl.LinkFromLogin(uow, signer, SEALER, LOGINS, BOX, clock)(
            OWNER, ticket=shown.ticket, account_id="555", channels=[Channel.FACEBOOK], expected_version=1
        )
        renew = sl.RenewMetaTokens(uow, BOX, LOGINS, clock)
        assert renew() == 0  # 60 days left: nothing to do
        clock.set(NOW + timedelta(days=55))  # 5 days left
        META.long_lived, META.exchanged = "EAAsecond-long-lived-0002", []
        assert renew() == 1
        assert META.exchanged == ["EAAfirst-long-lived-0001"]  # the old token is what is exchanged
        shop = uc.GetOwnChannels(uow)(OWNER)
        assert BOX.open(shop.meta_token_sealed) == "EAAsecond-long-lived-0002"
        assert shop.meta_token_expires_at == NOW + timedelta(days=115)
        clock.set(NOW + timedelta(days=200))  # long expired: the owner has to reconnect
        META.exchanged = []
        assert renew() == 0 and META.exchanged == []
    finally:
        META.long_lived = None


def test_facebook_token_exchange_returns_the_long_lived_token_or_nothing(monkeypatch):
    import httpx
    from marketing.infrastructure import social_login as module

    seen = {}

    def handler(request):
        seen["query"] = dict(request.url.params)
        if seen["query"]["fb_exchange_token"] == "refused":
            return httpx.Response(400, json={"error": {"message": "expired"}})
        return httpx.Response(200, json={"access_token": "EAAlong", "expires_in": 5_184_000})

    real = httpx.Client
    monkeypatch.setattr(
        module.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    )
    login = module.MetaLogin("app", "secret", "v21.0")
    got = login.long_lived_token(grant="short", now=NOW)
    assert got == LongLivedToken("EAAlong", NOW + timedelta(seconds=5_184_000))
    assert seen["query"]["grant_type"] == "fb_exchange_token" and seen["query"]["client_secret"] == "secret"
    assert login.long_lived_token(grant="refused", now=NOW) is None
    assert login.long_lived_token(grant="", now=NOW) is None

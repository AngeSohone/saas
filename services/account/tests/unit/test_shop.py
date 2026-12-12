from datetime import UTC, datetime
from decimal import Decimal

import pytest
from account.domain.model import (
    CurrencyNotAllowed,
    Invitation,
    InvitationInvalid,
    Shop,
    ShopMustHaveAnOwner,
)
from gnango_kernel.errors import AlreadyExists, PermissionDenied
from gnango_kernel.ids import new_id
from gnango_kernel.markets import Market
from gnango_kernel.money import Currency
from gnango_kernel.permissions import Role

OWNER = new_id()
NOW = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)


def a_shop(country: str = "SN", **kw) -> Shop:
    return Shop.create(
        name="Boutique Awa", country=country, owner_id=OWNER, owner_email="User-Test@Example.com", **kw
    )


def test_a_uemoa_shop_defaults_to_xof_and_18_percent_vat():
    shop = a_shop("CI")
    assert shop.market is Market.UEMOA
    assert shop.currency is Currency.XOF
    assert shop.tax_rate == Decimal("18")
    assert shop.role_of(OWNER) is Role.OWNER
    assert [e.TYPE for e in shop.pull_events()] == ["account.shop.created.v1", "account.member.added.v1"]


def test_a_uemoa_shop_cannot_price_in_euros():
    with pytest.raises(CurrencyNotAllowed):
        a_shop("SN", currency=Currency.EUR)


def test_a_european_shop_uses_euros_by_default_and_may_use_dollars():
    shop = a_shop("FR")
    assert (shop.market, shop.currency) == (Market.EUROPE, Currency.EUR)
    assert a_shop("FR", currency=Currency.USD).currency is Currency.USD


def test_vat_follows_the_country_not_only_the_market():
    assert (a_shop("BJ").currency, a_shop("BJ").tax_rate) == (Currency.XOF, Decimal("18"))
    assert a_shop("NE").tax_rate == Decimal("19")
    assert a_shop("FR").tax_rate == Decimal("20")
    assert a_shop("US").tax_rate == Decimal("0")


def test_the_last_owner_cannot_leave():
    shop = a_shop()
    with pytest.raises(ShopMustHaveAnOwner):
        shop.change_member(OWNER, active=False)
    with pytest.raises(ShopMustHaveAnOwner):
        shop.change_member(OWNER, role=Role.VENDOR)


def test_an_owner_can_step_down_once_another_owner_exists():
    shop = a_shop()
    other = new_id()
    shop.add_member(other, "moussa@example.com", Role.OWNER)
    shop.change_member(OWNER, role=Role.VENDOR)
    assert shop.role_of(OWNER) is Role.VENDOR


def test_admin_is_not_a_shop_role():
    with pytest.raises(Exception, match="role must be one of"):
        a_shop().add_member(new_id(), "x@example.com", Role.ADMIN)


def test_profile_rules():
    shop = a_shop()
    shop.update_profile(name="  Chez   Awa ", tax_rate=Decimal("18"), languages=["fr"], return_window_days=14)
    assert shop.name == "Chez Awa"
    with pytest.raises(Exception, match="tax rate"):
        shop.update_profile(tax_rate=Decimal("120"))
    with pytest.raises(Exception, match="languages"):
        shop.update_profile(languages=["de"])


def test_an_invitation_is_accepted_only_by_the_invited_verified_email():
    shop = a_shop()
    inv = Invitation.create(
        shop=shop, email="Moussa@Example.com", role=Role.VENDOR, invited_by=OWNER, now=NOW, ttl_days=7
    )
    with pytest.raises(PermissionDenied):
        inv.accept(user_id=new_id(), email="someone@example.com", email_verified=True, now=NOW)
    with pytest.raises(PermissionDenied):
        inv.accept(user_id=new_id(), email="moussa@example.com", email_verified=False, now=NOW)
    inv.accept(user_id=new_id(), email="moussa@example.com", email_verified=True, now=NOW)
    with pytest.raises(InvitationInvalid):
        inv.accept(user_id=new_id(), email="moussa@example.com", email_verified=True, now=NOW)


def test_an_invitation_expires():
    inv = Invitation.create(
        shop=a_shop(), email="m@example.com", role=Role.VENDOR, invited_by=OWNER, now=NOW, ttl_days=7
    )
    with pytest.raises(InvitationInvalid, match="expired"):
        inv.accept(
            user_id=new_id(),
            email="m@example.com",
            email_verified=True,
            now=datetime(2026, 12, 12, tzinfo=UTC),
        )


def test_cannot_invite_an_existing_member():
    with pytest.raises(AlreadyExists):
        Invitation.create(
            shop=a_shop(),
            email="user-test@example.com",
            role=Role.VENDOR,
            invited_by=OWNER,
            now=NOW,
            ttl_days=7,
        )

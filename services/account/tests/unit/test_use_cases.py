from datetime import UTC, datetime

import pytest
from account.application import use_cases as uc
from account.infrastructure.memory import InMemoryAccountUow
from gnango_kernel.clock import FixedClock
from gnango_kernel.errors import PermissionDenied, VersionConflict
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Actor, Permission, Role

AWA, MOUSSA = new_id(), new_id()
CLOCK = FixedClock(datetime(2026, 12, 4, tzinfo=UTC))


@pytest.fixture
def uow() -> InMemoryAccountUow:
    return InMemoryAccountUow()


def owner_of(shop_id):
    return Actor.for_role(AWA, shop_id, Role.OWNER)


def test_creating_a_shop_publishes_events_and_lists_it_for_the_owner(uow):
    shop = uc.CreateShop(uow)(user_id=AWA, email="user-test@example.com", name="Boutique Awa", country="SN")
    assert uow.event_types() == [
        "account.shop.created.v1",
        "account.member.added.v1",
        "account.subscription.changed.v1",  # every new shop starts on the Starter demo
    ]
    assert [(s.id, r) for s, r in uc.ListMyShops(uow)(AWA)] == [(shop.id, Role.OWNER)]
    assert uc.ListMyShops(uow)(MOUSSA) == []


def test_update_requires_the_current_version(uow):
    shop = uc.CreateShop(uow)(user_id=AWA, email="user-test@example.com", name="Boutique Awa", country="SN")
    updated = uc.UpdateShop(uow)(owner_of(shop.id), expected_version=1, name="Chez Awa")
    assert updated.version == 2
    with pytest.raises(VersionConflict):
        uc.UpdateShop(uow)(owner_of(shop.id), expected_version=1, name="Again")


def test_invite_then_accept_makes_a_vendor_who_is_authorized(uow):
    shop = uc.CreateShop(uow)(user_id=AWA, email="user-test@example.com", name="Boutique Awa", country="SN")
    inv = uc.InviteMember(uow, CLOCK)(owner_of(shop.id), email="moussa@example.com", role=Role.VENDOR)
    assert "account.member.invited.v1" in uow.event_types()

    joined, role = uc.AcceptInvitation(uow, CLOCK)(
        token=inv.token, user_id=MOUSSA, email="moussa@example.com", email_verified=True
    )
    assert (joined.id, role) == (shop.id, Role.VENDOR)

    decision = uc.Authorize(uow)(user_id=MOUSSA, shop_id=shop.id)
    assert decision.role is Role.VENDOR
    assert Permission.COST_READ not in decision.permissions


def test_strangers_and_deactivated_members_are_not_authorized(uow):
    shop = uc.CreateShop(uow)(user_id=AWA, email="user-test@example.com", name="Boutique Awa", country="SN")
    with pytest.raises(PermissionDenied):
        uc.Authorize(uow)(user_id=MOUSSA, shop_id=shop.id)
    inv = uc.InviteMember(uow, CLOCK)(owner_of(shop.id), email="moussa@example.com", role=Role.VENDOR)
    uc.AcceptInvitation(uow, CLOCK)(
        token=inv.token, user_id=MOUSSA, email="moussa@example.com", email_verified=True
    )
    uc.ChangeMember(uow)(owner_of(shop.id), MOUSSA, active=False)
    with pytest.raises(PermissionDenied):
        uc.Authorize(uow)(user_id=MOUSSA, shop_id=shop.id)


def test_vendors_cannot_manage_members(uow):
    shop = uc.CreateShop(uow)(user_id=AWA, email="user-test@example.com", name="Boutique Awa", country="SN")
    vendor = Actor.for_role(MOUSSA, shop.id, Role.VENDOR)
    with pytest.raises(PermissionDenied):
        uc.InviteMember(uow, CLOCK)(vendor, email="x@example.com", role=Role.VENDOR)

"""Roles, permissions and the acting user (docs/architecture/security.md#permissions)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from gnango_kernel.errors import PermissionDenied


class Role(StrEnum):
    ADMIN = "admin"  # Gnango platform staff (Keycloak realm role)
    OWNER = "owner"
    VENDOR = "vendor"


class Permission(StrEnum):
    SHOP_SETTINGS_READ = "account.shop.read"
    SHOP_SETTINGS_WRITE = "account.shop.write"
    MEMBERS_MANAGE = "account.members.manage"
    PAYOUTS_MANAGE = "account.payouts.manage"  # where the shop's money is paid: owners only
    BILLING_MANAGE = "account.billing.manage"  # the shop's plan payments: owners only
    CATALOG_READ = "catalog.read"
    CATALOG_WRITE = "catalog.write"
    COST_READ = "catalog.cost.read"
    PROVIDERS_READ = "catalog.providers.read"
    PROVIDERS_WRITE = "catalog.providers.write"
    STOCK_READ = "inventory.stock.read"
    STOCK_ADJUST = "inventory.stock.adjust"
    SUPPLY_WRITE = "inventory.supply.write"
    SUPPLY_RECEIVE = "inventory.supply.receive"
    LOCATIONS_MANAGE = "inventory.locations.manage"
    STOCK_COUNT = "inventory.stock.count"  # start a count and enter quantities (validating: STOCK_ADJUST)
    STOCK_TRANSFER = "inventory.stock.transfer"  # move goods between locations
    STOCK_RESERVE = "inventory.stock.reserve"  # hold units for an order being paid
    CAMPAIGNS_PUBLISH = "marketing.campaigns.publish"  # public posts: owners only (ADR-0009)
    CHANNELS_MANAGE = "marketing.channels.manage"  # link the shop's Facebook/WhatsApp catalogues, TikTok Shop
    SALES_READ = "sales.read"  # orders, payments, sales and receipts
    SALE_CREATE = "sales.sale.create"  # record a sale in the shop
    ORDERS_MANAGE = "sales.orders.manage"  # cancel an order waiting for payment
    CUSTOMERS_READ = "sales.customers.read"  # the customer book
    CUSTOMERS_WRITE = "sales.customers.write"


_OWNER = frozenset(Permission)
_VENDOR = frozenset(
    {
        Permission.SHOP_SETTINGS_READ,
        Permission.CATALOG_READ,
        Permission.PROVIDERS_READ,
        Permission.STOCK_READ,
        Permission.SUPPLY_WRITE,
        Permission.SUPPLY_RECEIVE,
        Permission.STOCK_COUNT,
        Permission.STOCK_TRANSFER,
        Permission.STOCK_RESERVE,
        Permission.SALES_READ,
        Permission.SALE_CREATE,
        Permission.ORDERS_MANAGE,
        Permission.CUSTOMERS_READ,
        Permission.CUSTOMERS_WRITE,
    }
)

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: _OWNER,
    Role.VENDOR: _VENDOR,
    Role.ADMIN: frozenset(),  # shop data only through audited support sessions (later)
}


@dataclass(frozen=True)
class Actor:
    user_id: UUID
    shop_id: UUID
    role: Role
    permissions: frozenset[Permission] = field(default=frozenset())

    @classmethod
    def for_role(cls, user_id: UUID, shop_id: UUID, role: Role) -> Actor:
        return cls(user_id, shop_id, role, ROLE_PERMISSIONS[role])

    def can(self, permission: Permission) -> bool:
        return permission in self.permissions

    def require(self, permission: Permission) -> None:
        if not self.can(permission):
            raise PermissionDenied(f"role '{self.role}' lacks permission '{permission}'")

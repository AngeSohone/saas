"""Inventory aggregates: StockItem (variant x location), Supply, Location."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
from enum import StrEnum
from uuid import UUID

from gnango_kernel.errors import DomainError, NotFound
from gnango_kernel.events import AggregateRoot
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, CurrencyMismatch, Money

from inventory.domain.events import LowStockDetected, StockChanged, SupplyReceived, SupplyReturned


class InsufficientStock(DomainError):
    code = "INSUFFICIENT_STOCK"


class InvalidSupplyState(DomainError):
    code = "INVALID_SUPPLY_STATE"


class MovementReason(StrEnum):
    SUPPLY = "supply"
    SALE = "sale"
    RETURN = "return"
    ADJUSTMENT = "adjustment"
    LOSS = "loss"
    TRANSFER = "transfer"
    COUNT = "count"
    OPENING = "opening"  # stock on hand declared when the catalogue was imported


# ---------------------------------------------------------------------------------------------------------
@dataclass(eq=False)
class Location(AggregateRoot):
    id: UUID
    shop_id: UUID
    name: str
    is_default: bool = False
    version: int = 1

    @classmethod
    def create(cls, *, shop_id: UUID, name: str, is_default: bool = False) -> Location:
        clean = " ".join((name or "").split())
        if not 1 <= len(clean) <= 80:
            raise DomainError("location name must be 1-80 characters", code="INVALID_LOCATION_NAME")
        return cls(id=new_id(), shop_id=shop_id, name=clean, is_default=is_default)


# ---------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class StockMovement:
    id: UUID
    shop_id: UUID
    variant_id: UUID
    location_id: UUID
    quantity: int
    reason: MovementReason
    on_hand_after: int
    occurred_at: datetime
    unit_cost: Money | None = None
    reference: str | None = None
    note: str | None = None
    actor_id: UUID | None = None
    provider_id: UUID | None = None  # set on supply receptions: where the goods came from


def weighted_average(on_hand: int, current: Money | None, quantity_in: int, unit_cost: Money) -> Money:
    """(on_hand x avg + qty_in x unit_cost) / (on_hand + qty_in); a fresh average when stock was <= 0."""
    if current is None or on_hand <= 0:
        return unit_cost
    if current.currency is not unit_cost.currency:
        raise CurrencyMismatch(
            f"stock is valued in {current.currency}, supply cost is in {unit_cost.currency}"
        )
    total = Decimal(on_hand * current.amount_minor + quantity_in * unit_cost.amount_minor)
    average = (total / Decimal(on_hand + quantity_in)).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
    return Money(int(average), current.currency)


@dataclass(eq=False)
class StockItem(AggregateRoot):
    id: UUID
    shop_id: UUID
    variant_id: UUID
    location_id: UUID
    label: str = ""
    on_hand: int = 0
    reserved: int = 0
    avg_cost: Money | None = None
    min_level: int = 0
    version: int = 1
    category_id: UUID | None = None  # copied from the catalog product, for filters and breakdowns

    @classmethod
    def open(
        cls,
        *,
        shop_id: UUID,
        variant_id: UUID,
        location_id: UUID,
        label: str = "",
        min_level: int = 0,
        category_id: UUID | None = None,
    ) -> StockItem:
        return cls(
            id=new_id(),
            shop_id=shop_id,
            variant_id=variant_id,
            location_id=location_id,
            label=label,
            min_level=min_level,
            category_id=category_id,
        )

    @property
    def available(self) -> int:
        return self.on_hand - self.reserved

    def is_low(self) -> bool:
        """At or below the minimum level (only when a minimum is set)."""
        return self.min_level > 0 and self.available <= self.min_level

    def value(self) -> Money | None:
        return None if self.avg_cost is None else self.avg_cost.times(max(self.on_hand, 0))

    def apply(
        self,
        quantity: int,
        reason: MovementReason,
        *,
        now: datetime,
        unit_cost: Money | None = None,
        reference: str | None = None,
        note: str | None = None,
        actor_id: UUID | None = None,
        provider_id: UUID | None = None,
    ) -> StockMovement:
        if quantity == 0:
            raise DomainError("a stock movement cannot be zero", code="ZERO_MOVEMENT")
        if reason is MovementReason.LOSS and quantity > 0:
            raise DomainError("a loss must decrease stock", code="INVALID_LOSS")
        if reason is MovementReason.SUPPLY and quantity < 0:
            raise DomainError("a supply must increase stock", code="INVALID_SUPPLY_MOVEMENT")
        if unit_cost is not None and unit_cost.is_negative():
            raise DomainError("unit cost cannot be negative", code="NEGATIVE_COST")
        new_on_hand = self.on_hand + quantity
        if new_on_hand < 0:  # the stock never goes below zero
            raise InsufficientStock(
                f"only {self.on_hand} in stock", available=self.available, requested=-quantity
            )
        was_low = self.is_low()
        if quantity > 0 and unit_cost is not None:
            self.avg_cost = weighted_average(self.on_hand, self.avg_cost, quantity, unit_cost)
        self.on_hand = new_on_hand
        movement = StockMovement(
            id=new_id(),
            shop_id=self.shop_id,
            variant_id=self.variant_id,
            location_id=self.location_id,
            quantity=quantity,
            reason=reason,
            on_hand_after=new_on_hand,
            occurred_at=now,
            unit_cost=unit_cost,
            reference=reference,
            note=note,
            actor_id=actor_id,
            provider_id=provider_id,
        )
        self.record(
            StockChanged(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                variant_id=self.variant_id,
                location_id=self.location_id,
                delta=quantity,
                reason=reason.value,
                on_hand=self.on_hand,
                reserved=self.reserved,
                available=self.available,
                avg_cost=self.avg_cost,
                reference=reference,
            )
        )
        self._check_low(was_low)
        return movement

    def take_up_to(
        self,
        quantity: int,
        reason: MovementReason,
        *,
        now: datetime,
        reference: str | None = None,
        actor_id: UUID | None = None,
    ) -> tuple[StockMovement | None, int]:
        """Takes out up to `quantity` units for a decrease that already happened elsewhere (a paid sale):
        never more than what is on hand, so the stock stops at zero. Returns the journal line (None when
        nothing was on hand) and the units that were missing."""
        taken = min(quantity, max(self.on_hand, 0))
        missing = quantity - taken
        if taken == 0:
            return None, missing
        note = f"{missing} missing: the stock stopped at zero" if missing else None
        return self.apply(-taken, reason, now=now, reference=reference, note=note, actor_id=actor_id), missing

    def reserve(self, quantity: int) -> None:
        """Hold units for an order being paid: they stay on hand but are no longer available."""
        if quantity <= 0:
            raise DomainError("reserve a positive quantity", code="INVALID_QUANTITY")
        if quantity > self.available:
            raise InsufficientStock(
                f"only {self.available} available", available=self.available, requested=quantity
            )
        was_low = self.is_low()
        self.reserved += quantity
        self._check_low(was_low)
        self.announce("reserved")

    def release(self, quantity: int) -> None:
        """Give held units back (order cancelled, payment expired, or the sale consumed them)."""
        self.reserved = max(0, self.reserved - quantity)
        self.announce("released")

    def announce(self, reason: str = "snapshot") -> None:
        """A StockChanged without movement: availability changed (units held or given back), or the
        current level is republished for consumers rebuilding their projections."""
        self.record(
            StockChanged(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                variant_id=self.variant_id,
                location_id=self.location_id,
                delta=0,
                reason=reason,
                on_hand=self.on_hand,
                reserved=self.reserved,
                available=self.available,
                avg_cost=self.avg_cost,
            )
        )

    def set_min_level(self, min_level: int) -> None:
        if min_level < 0:
            raise DomainError("minimum level cannot be negative", code="INVALID_MIN_LEVEL")
        was_low = self.is_low()
        self.min_level = min_level
        self._check_low(was_low)

    def _check_low(self, was_low: bool) -> None:
        if self.is_low() and not was_low:
            self.record(
                LowStockDetected(
                    shop_id=self.shop_id,
                    aggregate_id=self.id,
                    aggregate_version=self.version + 1,
                    variant_id=self.variant_id,
                    location_id=self.location_id,
                    label=self.label,
                    available=self.available,
                    min_level=self.min_level,
                )
            )


# ---------------------------------------------------------------------------------------------------------
class SupplyStatus(StrEnum):
    DRAFT = "draft"
    ORDERED = "ordered"
    PARTIALLY_RECEIVED = "partially_received"
    RECEIVED = "received"
    CANCELLED = "cancelled"


@dataclass
class SupplyLine:
    id: UUID
    variant_id: UUID
    label: str
    quantity_ordered: int
    unit_cost: Money
    quantity_received: int = 0
    quantity_returned: int = 0  # sent back to the provider (damaged, wrong item…)

    @property
    def remaining(self) -> int:
        return self.quantity_ordered - self.quantity_received

    @property
    def returnable(self) -> int:
        return self.quantity_received - self.quantity_returned

    @property
    def value(self) -> Money:
        return self.unit_cost.times(self.quantity_ordered)


@dataclass(frozen=True)
class SupplyLineSpec:
    variant_id: UUID
    quantity: int
    unit_cost: Money
    label: str = ""


@dataclass(frozen=True)
class Reception:
    line: SupplyLine
    quantity: int
    landed_unit_cost: Money


@dataclass(eq=False)
class Supply(AggregateRoot):
    id: UUID
    shop_id: UUID
    currency: Currency
    lines: list[SupplyLine]
    fees: Money
    discount: Money
    provider_id: UUID | None = None
    reference: str | None = None
    notes: str | None = None
    status: SupplyStatus = SupplyStatus.DRAFT
    location_id: UUID | None = None
    received_at: datetime | None = None
    version: int = 1

    _EDITABLE = (SupplyStatus.DRAFT, SupplyStatus.ORDERED)
    _RECEIVABLE = (SupplyStatus.DRAFT, SupplyStatus.ORDERED, SupplyStatus.PARTIALLY_RECEIVED)

    @classmethod
    def create(
        cls,
        *,
        shop_id: UUID,
        currency: Currency,
        lines: list[SupplyLineSpec],
        provider_id: UUID | None = None,
        fees: Money | None = None,
        discount: Money | None = None,
        reference: str | None = None,
        notes: str | None = None,
    ) -> Supply:
        supply = cls(
            id=new_id(),
            shop_id=shop_id,
            currency=currency,
            lines=[],
            fees=Money.zero(currency),
            discount=Money.zero(currency),
            provider_id=provider_id,
        )
        supply.update(
            lines=lines,
            fees=fees or Money.zero(currency),
            discount=discount or Money.zero(currency),
            reference=reference,
            notes=notes,
        )
        return supply

    # -- queries -----------------------------------------------------------------------
    @property
    def subtotal(self) -> Money:
        total = Money.zero(self.currency)
        for line in self.lines:
            total += line.value
        return total

    @property
    def total(self) -> Money:
        return self.subtotal + self.fees - self.discount

    def line(self, line_id: UUID) -> SupplyLine:
        found = next((ln for ln in self.lines if ln.id == line_id), None)
        if found is None:
            raise NotFound("supply line not found")
        return found

    # -- commands -----------------------------------------------------------------------
    def update(
        self,
        *,
        lines: list[SupplyLineSpec] | None = None,
        fees: Money | None = None,
        discount: Money | None = None,
        provider_id: UUID | None = None,
        reference: str | None = None,
        notes: str | None = None,
    ) -> None:
        if self.status not in self._EDITABLE:
            raise InvalidSupplyState(f"a {self.status} supply can no longer be edited")
        if lines is not None:
            self.lines = self._build_lines(lines)
        for name, amount in (("fees", fees), ("discount", discount)):
            if amount is not None:
                self._same_currency(amount)
                if amount.is_negative():
                    raise DomainError(f"{name} cannot be negative", code="NEGATIVE_AMOUNT")
                setattr(self, name, amount)
        if self.total.is_negative():
            raise DomainError("discount is larger than the supply value", code="DISCOUNT_TOO_LARGE")
        if provider_id is not None:
            self.provider_id = provider_id
        if reference is not None:
            self.reference = reference.strip()[:80] or None
        if notes is not None:
            self.notes = notes.strip()[:1000] or None

    def mark_ordered(self) -> None:
        if self.status is not SupplyStatus.DRAFT:
            raise InvalidSupplyState(f"only a draft can be ordered (status: {self.status})")
        self.status = SupplyStatus.ORDERED

    def cancel(self) -> None:
        if self.status not in self._EDITABLE:
            raise InvalidSupplyState(f"a {self.status} supply cannot be cancelled")
        self.status = SupplyStatus.CANCELLED

    def receive(
        self, *, location_id: UUID, now: datetime, quantities: dict[UUID, int] | None = None
    ) -> list[Reception]:
        """Receive all remaining quantities, or the given ones per line. Fees and discount are spread over
        the lines pro rata to their ordered value, giving each line a landed unit cost."""
        if self.status not in self._RECEIVABLE:
            raise InvalidSupplyState(f"a {self.status} supply cannot be received")
        if self.location_id is not None and self.location_id != location_id:
            raise DomainError("all receptions of a supply go to the same location", code="LOCATION_MISMATCH")
        wanted = (
            quantities
            if quantities is not None
            else {ln.id: ln.remaining for ln in self.lines if ln.remaining}
        )
        if not wanted or all(q == 0 for q in wanted.values()):
            raise DomainError("nothing to receive", code="NOTHING_TO_RECEIVE")
        extras = (self.fees - self.discount).allocate([ln.value.amount_minor for ln in self.lines])
        landed = {
            ln.id: self._landed_unit_cost(ln, extra) for ln, extra in zip(self.lines, extras, strict=True)
        }

        receptions = []
        for line_id, quantity in wanted.items():
            line = self.line(line_id)
            if quantity < 0 or quantity > line.remaining:
                raise DomainError(
                    f"can receive between 0 and {line.remaining} of '{line.label}'",
                    code="INVALID_RECEIVED_QUANTITY",
                )
            if quantity:
                line.quantity_received += quantity
                receptions.append(Reception(line, quantity, landed[line.id]))
        complete = all(ln.remaining == 0 for ln in self.lines)
        self.status = SupplyStatus.RECEIVED if complete else SupplyStatus.PARTIALLY_RECEIVED
        self.location_id, self.received_at = location_id, now
        self.record(
            SupplyReceived(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                provider_id=self.provider_id,
                reference=self.reference,
                location_id=location_id,
                complete=complete,
                lines=[
                    {
                        "variant_id": str(r.line.variant_id),
                        "label": r.line.label,
                        "quantity": r.quantity,
                        "landed_unit_cost": r.landed_unit_cost.as_dict(),
                    }
                    for r in receptions
                ],
            )
        )
        return receptions

    def return_to_provider(
        self, *, quantities: dict[UUID, int], now: datetime, reason: str | None = None
    ) -> list[tuple[SupplyLine, int]]:
        """Send received goods back to the provider; the stock leaves the supply's location."""
        if self.status not in (SupplyStatus.PARTIALLY_RECEIVED, SupplyStatus.RECEIVED):
            raise InvalidSupplyState("only received goods can be returned")
        returned = []
        for line_id, quantity in quantities.items():
            line = self.line(line_id)
            if quantity < 0 or quantity > line.returnable:
                raise DomainError(
                    f"can return between 0 and {line.returnable} of '{line.label}'",
                    code="INVALID_RETURNED_QUANTITY",
                )
            if quantity:
                line.quantity_returned += quantity
                returned.append((line, quantity))
        if not returned:
            raise DomainError("nothing to return", code="NOTHING_TO_RETURN")
        self.record(
            SupplyReturned(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                provider_id=self.provider_id,
                reason=(reason or "").strip()[:300] or None,
                lines=[
                    {"variant_id": str(ln.variant_id), "label": ln.label, "quantity": q} for ln, q in returned
                ],
            )
        )
        return returned

    # -- internals -----------------------------------------------------------------------
    def _same_currency(self, money: Money) -> None:
        if money.currency is not self.currency:
            raise CurrencyMismatch(f"supply is in {self.currency}, got {money.currency}")

    def _build_lines(self, specs: list[SupplyLineSpec]) -> list[SupplyLine]:
        if not specs:
            raise DomainError("a supply needs at least one line", code="LINES_REQUIRED")
        if len({s.variant_id for s in specs}) != len(specs):
            raise DomainError("each product variant may appear only once", code="DUPLICATE_LINE")
        lines = []
        for spec in specs:
            self._same_currency(spec.unit_cost)
            if spec.quantity <= 0:
                raise DomainError("quantities must be positive", code="INVALID_QUANTITY")
            if spec.unit_cost.is_negative():
                raise DomainError("unit cost cannot be negative", code="NEGATIVE_COST")
            label = " ".join(spec.label.split())[:160] or f"variant {str(spec.variant_id)[:8]}"
            lines.append(SupplyLine(new_id(), spec.variant_id, label, spec.quantity, spec.unit_cost))
        return lines

    @staticmethod
    def _landed_unit_cost(line: SupplyLine, line_extra: Money) -> Money:
        per_unit = line_extra.divided_by(line.quantity_ordered)
        landed = line.unit_cost + per_unit
        return landed if not landed.is_negative() else Money.zero(landed.currency)


@dataclass
class VariantRef:
    """Projection of catalog variants (label, minimum stock, product category)."""

    variant_id: UUID
    shop_id: UUID
    product_id: UUID
    label: str
    min_stock: int = 0
    active: bool = True
    category_id: UUID | None = None


@dataclass
class ShopSettings:
    shop_id: UUID
    currency: Currency

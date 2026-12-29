"""Stock operations beyond single movements: reservations (orders being paid), inventory counts and
transfers between locations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from gnango_kernel.errors import DomainError, NotFound
from gnango_kernel.events import AggregateRoot
from gnango_kernel.ids import new_id
from gnango_kernel.money import Money

from inventory.domain.events import (
    ReservationExpired,
    ReservationHeld,
    ReservationRefused,
    StockCounted,
    StockTransferred,
)

MAX_LINES = 500


# --- reservations ----------------------------------------------------------------------------------------
class ReservationStatus(StrEnum):
    ACTIVE = "active"  # units held, the order is being paid
    CONFIRMED = "confirmed"  # paid: the units left the stock (sale)
    RELEASED = "released"  # order cancelled
    EXPIRED = "expired"  # not paid in time
    REFUSED = "refused"  # not enough stock when the order was placed: nothing held


class InvalidReservationState(DomainError):
    code = "INVALID_RESERVATION_STATE"


@dataclass(frozen=True)
class ReservationLine:
    variant_id: UUID
    location_id: UUID
    quantity: int


@dataclass(frozen=True)
class Shortage:
    variant_id: UUID
    requested: int
    available: int


@dataclass(eq=False)
class Reservation(AggregateRoot):
    """Units held for one order (`reference`, e.g. the order id) until it is paid, cancelled or expires."""

    id: UUID
    shop_id: UUID
    reference: str
    lines: list[ReservationLine]
    created_at: datetime
    expires_at: datetime
    status: ReservationStatus = ReservationStatus.ACTIVE
    version: int = 1

    @classmethod
    def hold(
        cls, *, shop_id: UUID, reference: str, lines: list[ReservationLine], now: datetime, ttl: timedelta
    ) -> Reservation:
        reference = (reference or "").strip()
        if not 1 <= len(reference) <= 100:
            raise DomainError("a reservation needs its order reference", code="INVALID_REFERENCE")
        if not lines or len(lines) > MAX_LINES:
            raise DomainError("reserve 1 to 500 lines", code="LINES_REQUIRED")
        if any(line.quantity <= 0 for line in lines):
            raise DomainError("quantities must be positive", code="INVALID_QUANTITY")
        if not timedelta(minutes=1) <= ttl <= timedelta(days=7):
            raise DomainError("a reservation lasts 1 minute to 7 days", code="INVALID_TTL")
        reservation = cls(new_id(), shop_id, reference, list(lines), now, now + ttl)
        reservation.record(
            ReservationHeld(
                shop_id=shop_id,
                aggregate_id=reservation.id,
                reference=reference,
                expires_at=reservation.expires_at.isoformat(),
                lines=[{"variant_id": str(x.variant_id), "quantity": x.quantity} for x in lines],
            )
        )
        return reservation

    @classmethod
    def refuse(
        cls,
        *,
        shop_id: UUID,
        reference: str,
        lines: list[ReservationLine],
        now: datetime,
        shortages: list[Shortage],
    ) -> Reservation:
        """Kept (refused) so a replayed order gets the same answer and the refusal is traced."""
        reservation = cls(new_id(), shop_id, reference.strip()[:100], list(lines), now, now)
        reservation.status = ReservationStatus.REFUSED
        reservation.record(
            ReservationRefused(
                shop_id=shop_id,
                aggregate_id=reservation.id,
                reference=reservation.reference,
                shortages=[
                    {"variant_id": str(x.variant_id), "requested": x.requested, "available": x.available}
                    for x in shortages
                ],
            )
        )
        return reservation

    def is_expired(self, now: datetime) -> bool:
        return self.status is ReservationStatus.ACTIVE and now >= self.expires_at

    def _close(self, status: ReservationStatus) -> None:
        if self.status is not ReservationStatus.ACTIVE:
            raise InvalidReservationState(f"the reservation is already {self.status}")
        self.status = status

    def confirm(self, now: datetime) -> None:
        if self.is_expired(now):
            raise InvalidReservationState("the reservation expired: reserve again")
        self._close(ReservationStatus.CONFIRMED)

    def settle(self) -> None:
        """The order was paid (even after the deadline, if not yet expired by the worker): a sale."""
        self._close(ReservationStatus.CONFIRMED)

    def release(self) -> None:
        self._close(ReservationStatus.RELEASED)

    def extend(self, until: datetime) -> None:
        """The customer pays by transfer: the units wait longer (never shorter)."""
        if self.status is ReservationStatus.ACTIVE and until > self.expires_at:
            self.expires_at = until

    def expire(self, now: datetime) -> None:
        if not self.is_expired(now):
            raise InvalidReservationState("the reservation has not expired")
        self._close(ReservationStatus.EXPIRED)
        self.record(
            ReservationExpired(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                reference=self.reference,
                lines=[{"variant_id": str(x.variant_id), "quantity": x.quantity} for x in self.lines],
            )
        )


# --- inventory counts ------------------------------------------------------------------------------------
class CountStatus(StrEnum):
    OPEN = "open"
    VALIDATED = "validated"
    CANCELLED = "cancelled"


class InvalidCountState(DomainError):
    code = "INVALID_COUNT_STATE"


@dataclass
class CountLine:
    variant_id: UUID
    label: str
    expected: int  # on hand when the count started
    unit_cost: Money | None  # weighted-average cost then: values the difference
    counted: int | None = None

    @property
    def difference(self) -> int | None:
        return None if self.counted is None else self.counted - self.expected


@dataclass(frozen=True)
class CountSnapshot:
    """A stock line as the count starts."""

    variant_id: UUID
    label: str
    on_hand: int
    unit_cost: Money | None


@dataclass(eq=False)
class StockCount(AggregateRoot):
    """A physical count of one location (all of it, or one category). Lines start with the expected
    quantity; counters enter what they find; validation posts the differences as COUNT movements."""

    id: UUID
    shop_id: UUID
    location_id: UUID
    lines: list[CountLine]
    created_at: datetime
    created_by: UUID
    name: str = ""
    category_id: UUID | None = None
    status: CountStatus = CountStatus.OPEN
    validated_at: datetime | None = None
    validated_by: UUID | None = None
    version: int = 1

    @classmethod
    def start(
        cls,
        *,
        shop_id: UUID,
        location_id: UUID,
        snapshot: list[CountSnapshot],
        now: datetime,
        by: UUID,
        name: str = "",
        category_id: UUID | None = None,
    ) -> StockCount:
        lines = [CountLine(s.variant_id, s.label, max(s.on_hand, 0), s.unit_cost) for s in snapshot]
        return cls(
            new_id(),
            shop_id,
            location_id,
            sorted(lines, key=lambda line: line.label.lower()),
            now,
            by,
            " ".join(name.split())[:80],
            category_id,
        )

    def _open(self) -> None:
        if self.status is not CountStatus.OPEN:
            raise InvalidCountState(f"the count is {self.status}")

    def line(self, variant_id: UUID) -> CountLine | None:
        return next((line for line in self.lines if line.variant_id == variant_id), None)

    def enter(self, counted: dict[UUID, int | None], found: dict[UUID, CountSnapshot] | None = None) -> None:
        """Record counted quantities (None clears a line). A product not expected here but found on the
        shelf joins the count with `found` (its expected quantity is what the system has, often 0)."""
        self._open()
        for variant_id, quantity in counted.items():
            if quantity is not None and not 0 <= quantity <= 1_000_000:
                raise DomainError("a counted quantity is 0 to 1,000,000", code="INVALID_COUNTED_QUANTITY")
            line = self.line(variant_id)
            if line is None:
                snap = (found or {}).get(variant_id)
                if snap is None:
                    raise NotFound("this product is not in the count")
                if len(self.lines) >= 10_000:
                    raise DomainError("a count holds at most 10,000 lines", code="COUNT_TOO_LARGE")
                line = CountLine(variant_id, snap.label, max(snap.on_hand, 0), snap.unit_cost)
                self.lines.append(line)
            line.counted = quantity

    def differences(self) -> list[CountLine]:
        return [line for line in self.lines if line.difference]

    def validate(self, *, now: datetime, by: UUID) -> list[CountLine]:
        """Lines not counted are left as they are; the others get their difference posted."""
        self._open()
        if not any(line.counted is not None for line in self.lines):
            raise DomainError("count at least one product before validating", code="NOTHING_COUNTED")
        self.status, self.validated_at, self.validated_by = CountStatus.VALIDATED, now, by
        diffs = self.differences()
        self.record(
            StockCounted(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                location_id=self.location_id,
                lines=sum(1 for line in self.lines if line.counted is not None),
                differences=[{"variant_id": str(d.variant_id), "delta": d.difference} for d in diffs],
            )
        )
        return diffs

    def cancel(self) -> None:
        self._open()
        self.status = CountStatus.CANCELLED


# --- transfers -------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class TransferLine:
    variant_id: UUID
    label: str
    quantity: int
    unit_cost: Money | None = None  # the source's average cost, carried to the destination


@dataclass(eq=False)
class Transfer(AggregateRoot):
    """Goods moved from one location to another (shop <-> warehouse), at their average cost."""

    id: UUID
    shop_id: UUID
    from_location_id: UUID
    to_location_id: UUID
    lines: list[TransferLine]
    occurred_at: datetime
    by: UUID
    note: str | None = None
    version: int = 1

    @classmethod
    def make(
        cls,
        *,
        shop_id: UUID,
        from_location_id: UUID,
        to_location_id: UUID,
        lines: list[TransferLine],
        now: datetime,
        by: UUID,
        note: str | None = None,
    ) -> Transfer:
        if from_location_id == to_location_id:
            raise DomainError("choose two different locations", code="SAME_LOCATION")
        if not lines or len(lines) > MAX_LINES:
            raise DomainError("transfer 1 to 500 lines", code="LINES_REQUIRED")
        if len({line.variant_id for line in lines}) != len(lines):
            raise DomainError("each product variant may appear only once", code="DUPLICATE_LINE")
        if any(line.quantity <= 0 for line in lines):
            raise DomainError("quantities must be positive", code="INVALID_QUANTITY")
        transfer = cls(
            new_id(),
            shop_id,
            from_location_id,
            to_location_id,
            list(lines),
            now,
            by,
            (note or "").strip()[:500] or None,
        )
        transfer.record(
            StockTransferred(
                shop_id=shop_id,
                aggregate_id=transfer.id,
                from_location_id=from_location_id,
                to_location_id=to_location_id,
                lines=[{"variant_id": str(x.variant_id), "quantity": x.quantity} for x in lines],
            )
        )
        return transfer

    @property
    def reference(self) -> str:
        return f"transfer:{self.id}"

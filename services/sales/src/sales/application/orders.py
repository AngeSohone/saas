"""Orders, payments, sales and receipts.

Online (the public payment page `/p/{shop}/{product}`): the customer gives their phone number, name and
social account and places the order; inventory holds the units (`sales.order.placed.v1`); the customer
pays (SPI or card, ADR-0010); the confirmed payment turns the order into a sale with a numbered receipt.

In the shop: a vendor records the sale with the customer's phone number; it is paid at once (cash or
mobile money received by the shop) and gets its receipt too.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from gnango_kernel.clock import Clock
from gnango_kernel.errors import DomainError, NotFound
from gnango_kernel.money import Money
from gnango_kernel.permissions import Actor, Permission

from sales.application.customers import customer_for, page_size
from sales.application.ports import PaymentGateway, ReceiptRenderer, SalesUnitOfWork, UowFactory
from sales.domain.model import (
    MANUAL_HOLD,
    MANUAL_METHODS,
    OPEN_STATUSES,
    SOCIAL_CHANNELS,
    Buyer,
    CategoryRef,
    Channel,
    ConsentSource,
    Customer,
    DeliveryAddress,
    DeliveryOption,
    InsufficientStock,
    InvalidOrderState,
    Order,
    OrderLine,
    OrderStatus,
    PayerInfo,
    Payment,
    PaymentMethod,
    PaymentStatus,
    ProductRef,
    Promo,
    ReviewSummary,
    Sale,
    ShopProfile,
    clean_email,
    clean_handle,
    order_number,
    receipt_number,
)
from sales.domain.phone import normalise_phone

MAX_ONLINE_UNITS = 20  # per online order: a public page must not let anyone hold the whole stock


class PaymentUnavailable(DomainError):
    code = "PAYMENT_UNAVAILABLE"


class ProductUnavailable(DomainError):
    code = "PRODUCT_UNAVAILABLE"


class SocialAccountRequired(DomainError):
    code = "SOCIAL_ACCOUNT_REQUIRED"


def _shop(uow: SalesUnitOfWork, shop_id: UUID) -> ShopProfile:
    shop = uow.shops.get(shop_id)
    if shop is None or shop.currency is None or not shop.name:
        raise NotFound("shop not found")
    return shop


def _handle(channel: Channel, handle: str | None) -> str | None:
    """Social orders keep the buyer's account: required on Facebook, Instagram and TikTok; on WhatsApp
    the phone number is the account unless another is given (see `_buyer`)."""
    handle = clean_handle(handle)
    if channel in SOCIAL_CHANNELS and channel is not Channel.WHATSAPP and handle is None:
        raise SocialAccountRequired(f"give the customer's {channel.value} account", channel=channel.value)
    return handle


def _line(
    product: ProductRef | None,
    variant_id: UUID,
    quantity: int,
    shop: ShopProfile,
    price: Money | None,
    now: datetime,
):
    variant = product.variants.get(variant_id) if product and product.active else None
    if product is None or variant is None:
        raise ProductUnavailable("this product is not on sale", variant_id=variant_id)
    unit_price = price if price is not None else product.price_at(variant_id, shop.currency, now)
    if unit_price is None:
        raise ProductUnavailable("this product has no price in the shop currency", variant_id=variant_id)
    rate = product.tax_rate if product.tax_rate is not None else shop.tax_rate  # the price includes this VAT
    image = product.images[0] if product.images else None
    return OrderLine(
        variant_id, product.product_id, product.title(variant_id), quantity, unit_price, rate, image
    )


def _buyer(
    customer: Customer, name: str, channel: Channel, handle: str | None, email: str | None = None
) -> Buyer:
    if channel is Channel.WHATSAPP and handle is None:
        handle = customer.phone
    return Buyer(customer.id, name.strip() or customer.name, customer.phone, handle, email or customer.email)


def _learn_payer(uow: SalesUnitOfWork, order: Order, payer: PayerInfo) -> None:
    """Each payment enriches the order's customer with what the provider knows (name, email, country, city),
    filling gaps only. Never a second customer: the buyer was matched by phone when the order was placed and
    an email another customer already holds is not taken."""
    customer = uow.customers.get(order.buyer.customer_id, for_update=True)
    if customer is None:
        return
    holder = uow.customers.by_email(payer.email) if payer.email else None
    if customer.learn_payer(payer, email_taken=holder is not None and holder.id != customer.id):
        uow.customers.save(customer)


def _subtotal(lines: list[OrderLine], shop: ShopProfile) -> Money:
    total = Money.zero(shop.currency)  # type: ignore[arg-type]  # _shop checked it
    for line in lines:
        total = total + line.total
    return total


def _ensure_available(uow: SalesUnitOfWork, lines: list[OrderLine]) -> None:
    """The units are free in the stock (inventory's last word, every location together), or
    InsufficientStock says what is short."""
    wanted: dict[UUID, int] = {}
    for line in lines:
        wanted[line.variant_id] = wanted.get(line.variant_id, 0) + line.quantity
    available = uow.availability.available(sorted(wanted, key=str))
    shortages = [
        {
            "variant_id": str(variant_id),
            "requested": quantity,
            "available": max(available.get(variant_id, 0), 0),
        }
        for variant_id, quantity in sorted(wanted.items(), key=lambda x: str(x[0]))
        if quantity > max(available.get(variant_id, 0), 0)
    ]
    if shortages:
        raise InsufficientStock(shortages)


def _complete(uow: SalesUnitOfWork, order: Order, payment: Payment, now: datetime) -> Sale:
    """Payment confirmed: the order is paid, the sale and its receipt number are recorded, and the
    customer's history is updated.

    The stock never goes below zero: units inventory still holds for the order are its own; otherwise (a
    payment after the hold ended or the order closed) they must still be free, or nothing is recorded and
    InsufficientStock says what is short."""
    if order.status is not OrderStatus.PAID:
        if not order.stock_is_held:
            _ensure_available(uow, list(order.lines))
        order.mark_paid(now)
    number = uow.counters.next(order.shop_id, f"receipt:{now.year}")
    sale = Sale.of(order, payment, receipt_number(now.year, number))
    uow.sales.add(sale)
    customer = uow.customers.get(order.buyer.customer_id, for_update=True)
    if customer is not None:
        customer.record_purchase(order.total, now)
        uow.customers.save(customer)
    return sale


# --- views -----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class StorefrontVariant:
    variant_id: UUID
    label: str
    price: Money | None
    available: bool
    compare_at: Money | None = None  # the price before the sale, when one is running


@dataclass(frozen=True)
class Storefront:
    shop: ShopProfile
    product: ProductRef
    variants: list[StorefrontVariant]
    methods: list[PaymentMethod]
    max_quantity: int = MAX_ONLINE_UNITS
    sale: Promo | None = None


@dataclass(frozen=True)
class OrderView:
    order: Order
    shop: ShopProfile
    payments: list[Payment] = field(default_factory=list)
    sale: Sale | None = None
    methods: list[PaymentMethod] = field(default_factory=list)


def _methods(shop: ShopProfile, gateway: PaymentGateway, now: datetime) -> list[PaymentMethod]:
    """Allowed for the shop (plan, approved payouts, not blocked) and supported by the gateway."""
    online = [m for m in shop.online_methods(now) if gateway.available(m)]
    manual = shop.manual_methods(now)  # PayPal / bank: the owner's own details, no gateway
    if shop.paypal_checkout_open(now) and gateway.available(PaymentMethod.PAYPAL_CHECKOUT):
        online.append(
            PaymentMethod.PAYPAL_CHECKOUT
        )  # connected PayPal: confirmed by PayPal, replaces the manual one
        manual = [m for m in manual if m is not PaymentMethod.PAYPAL]
    return [*online, *manual]


def _check_pay_on_delivery(shop: ShopProfile, gateway: PaymentGateway, now: datetime, wanted: bool) -> None:
    """Payment on delivery: where the shop offers it; the courier collects by SPI, so SPI must work."""
    if not wanted:
        return
    if not shop.offers_pay_on_delivery() or PaymentMethod.SPI not in _methods(shop, gateway, now):
        raise DomainError("this shop does not offer payment on delivery", code="PAY_ON_DELIVERY_UNAVAILABLE")


def _view(
    uow: SalesUnitOfWork, order: Order, gateway: PaymentGateway | None = None, now: datetime | None = None
) -> OrderView:
    shop = uow.shops.get(order.shop_id) or ShopProfile(order.shop_id)
    return OrderView(
        order=order,
        shop=shop,
        payments=uow.payments.for_order(order.id),
        sale=uow.sales.for_order(order.id),
        methods=_methods(shop, gateway, now) if gateway and now else [],
    )


def _by_token(uow_factory: UowFactory, token: str) -> Order:
    """Public pages know an order by its token only: find its shop across tenants (read only)."""
    with uow_factory(system=True) as uow:
        order = uow.orders.by_token(token) if 10 <= len(token) <= 64 else None
    if order is None:
        raise NotFound("order not found")
    return order


# --- public: the payment page ----------------------------------------------------------------------------
@dataclass(frozen=True)
class GetStorefront:
    uow: UowFactory
    gateway: PaymentGateway
    clock: Clock

    def __call__(self, shop_id: UUID, product_id: UUID) -> Storefront:
        with self.uow(shop_id) as uow:
            shop = _shop(uow, shop_id)
            product = uow.products.get(product_id)
            if product is None or not product.active or not product.variants:
                raise NotFound("product not found")
            available = uow.availability.available(list(product.variants))
        now = self.clock.now()
        sale = product.sale(now)
        variants = [
            StorefrontVariant(
                variant_id=variant_id,
                label=info.label() or product.name,
                price=product.price_at(variant_id, shop.currency, now),
                available=available.get(variant_id, 0) > 0,
                compare_at=info.price(shop.currency) if sale else None,
            )
            for variant_id, info in product.variants.items()
        ]
        return Storefront(shop, product, variants, _methods(shop, self.gateway, now), sale=sale)


CATALOG_MAX = 100


@dataclass(frozen=True)
class CatalogItem:
    product: ProductRef
    price_from: Money | None
    available: bool
    category: CategoryRef | None = None
    variants: list[StorefrontVariant] = field(default_factory=list)
    reviews: ReviewSummary | None = None
    sale: Promo | None = None


@dataclass(frozen=True)
class Catalog:
    shop: ShopProfile
    items: list[CatalogItem]
    methods: list[PaymentMethod]
    categories: list[CategoryRef] = field(default_factory=list)  # the ones that hold an item, with parents
    reviews: ReviewSummary | None = None  # what customers say about the shop


@dataclass(frozen=True)
class ResolveShopSlug:
    """A subdomain to its shop (404 when no shop has it, or it is not a shop with a catalogue yet)."""

    uow: UowFactory

    def __call__(self, slug: str) -> ShopProfile:
        with self.uow(system=True) as uow:
            shop = uow.shops.by_slug(slug.strip().lower())
        if shop is None or shop.currency is None or not shop.name:
            raise NotFound("shop not found")
        return shop


@dataclass(frozen=True)
class GetCatalog:
    """The shop's products on sale, each with the lowest price: the page shared on social networks."""

    uow: UowFactory
    gateway: PaymentGateway
    clock: Clock

    def __call__(self, shop_id: UUID) -> Catalog:
        with self.uow(shop_id) as uow:
            shop = _shop(uow, shop_id)
            products = uow.products.on_sale(shop_id, CATALOG_MAX)
            known = {c.category_id: c for c in uow.categories.for_shop(shop_id)}
            available = uow.availability.available([v for p in products for v in p.variants])
            summaries = uow.reviews.summaries([shop_id, *(p.product_id for p in products)])
        items = []
        now = self.clock.now()
        for p in products:
            sale = p.sale(now)
            prices = [m for v in p.variants if (m := p.price_at(v, shop.currency, now)) is not None]
            items.append(
                CatalogItem(
                    p,
                    min(prices, key=lambda m: m.amount_minor) if prices else None,
                    any(available.get(v, 0) > 0 for v in p.variants),
                    known.get(p.category_id) if p.category_id else None,
                    [
                        StorefrontVariant(
                            variant_id=v,
                            label=info.label() or p.name,
                            price=p.price_at(v, shop.currency, now),
                            available=available.get(v, 0) > 0,
                            compare_at=info.price(shop.currency) if sale else None,
                        )
                        for v, info in p.variants.items()
                    ],
                    summaries.get(p.product_id),
                    sale,
                )
            )
        used: dict[UUID, CategoryRef] = {}
        for item in items:
            c = item.category
            while c is not None and c.category_id not in used:  # the parent too, so the tree is whole
                used[c.category_id] = c
                c = known.get(c.parent_id) if c.parent_id else None
        categories = sorted(used.values(), key=lambda c: (c.parent_id is not None, c.name.lower()))
        return Catalog(
            shop, items, _methods(shop, self.gateway, self.clock.now()), categories, summaries.get(shop_id)
        )


@dataclass(frozen=True)
class PlaceOrder:
    uow: UowFactory
    gateway: PaymentGateway
    clock: Clock

    def __call__(
        self,
        shop_id: UUID,
        *,
        variant_id: UUID | None = None,
        quantity: int = 1,
        items: list[tuple[UUID, int]] | None = None,
        phone: str,
        name: str,
        channel: Channel,
        social_handle: str | None = None,
        campaign_id: UUID | None = None,
        whatsapp_consent: bool = False,
        delivery: DeliveryAddress,
        delivery_option: DeliveryOption = DeliveryOption.STANDARD,
        pay_on_delivery: bool = False,
        email: str | None = None,
        language: str = "fr",
    ) -> Order:
        if channel is Channel.STORE:
            raise DomainError("online orders come from a channel, not the shop", code="INVALID_CHANNEL")
        wanted: dict[UUID, int] = {}
        for item_variant, item_quantity in items or ([(variant_id, quantity)] if variant_id else []):
            wanted[item_variant] = (
                wanted.get(item_variant, 0) + item_quantity
            )  # the same article twice: one line
        if not wanted or any(q < 1 for q in wanted.values()) or sum(wanted.values()) > MAX_ONLINE_UNITS:
            raise DomainError(
                f"order 1 to {MAX_ONLINE_UNITS} units online", code="INVALID_QUANTITY", max=MAX_ONLINE_UNITS
            )
        now = self.clock.now()
        with self.uow(shop_id) as uow:
            shop = _shop(uow, shop_id)
            if not _methods(shop, self.gateway, now):
                # no stock is held, and no customer data kept, for an order that could never be paid
                raise PaymentUnavailable("this shop does not take online payments yet")
            _check_pay_on_delivery(shop, self.gateway, now, pay_on_delivery)
            address = clean_email(email)
            if shop.collects_email() and address is None:
                raise DomainError("give an email address for the order's emails", code="EMAIL_REQUIRED")
            order_lines = [
                _line(uow.products.by_variant(v), v, q, shop, None, now) for v, q in wanted.items()
            ]
            subtotal = _subtotal(order_lines, shop)
            handle = _handle(channel, social_handle)
            customer = customer_for(
                uow, shop, phone=phone, name=name, channel=channel, handle=handle, now=now
            )
            if whatsapp_consent and customer.agree_whatsapp(ConsentSource.CHECKOUT, now):
                uow.customers.save(customer)  # ticked on the payment page: their own act
            if customer.learn_payer(PayerInfo(city=delivery.city, country=delivery.country)):
                uow.customers.save(customer)  # the delivery city fills the customer's, if unknown
            order = Order.place(
                shop_id=shop_id,
                number=order_number(uow.counters.next(shop_id, "order")),
                channel=channel,
                buyer=_buyer(customer, name, channel, handle, address),
                lines=order_lines,
                currency=shop.currency,  # type: ignore[arg-type]  # _shop checked it
                now=now,
                campaign_id=campaign_id,
                delivery=delivery,
                delivery_fee=shop.delivery_fee_for(subtotal, delivery_option),
                delivery_option=delivery_option,
                delivery_tax_rate=shop.tax_rate,
                pay_on_delivery=pay_on_delivery,
                language=language,
            )
            uow.orders.add(order)
            uow.commit()
        return order


@dataclass(frozen=True)
class GetPublicOrder:
    uow: UowFactory
    gateway: PaymentGateway
    clock: Clock

    def __call__(self, token: str) -> OrderView:
        found = _by_token(self.uow, token)
        with self.uow(found.shop_id) as uow:
            order = uow.orders.get(found.id)
            assert order is not None
            return _view(uow, order, self.gateway, self.clock.now())


@dataclass(frozen=True)
class GetCourierDelivery:
    """The courier's page, known by its own token (not the customer's): who to call, where to go, how much
    to collect. It shows the order's state, so the courier sees the payment arrive."""

    uow: UowFactory
    clock: Clock

    def __call__(self, courier_token: str) -> OrderView:
        with self.uow(system=True) as uow:
            found = uow.orders.by_courier_token(courier_token) if 10 <= len(courier_token) <= 64 else None
        if found is None or not found.courier_link_ready():  # no link before the courier and amount are set
            raise NotFound("delivery not found")
        with self.uow(found.shop_id) as uow:
            order = uow.orders.get(found.id)
            assert order is not None
            return _view(uow, order)


@dataclass(frozen=True)
class ConfirmDelivery:
    """The courier hands the order over, with no account (the link is the key). Cash: they took the money, so
    the order is paid in cash (sale, receipt and stock out, like any payment) and delivered. Already paid
    by SPI: it is only marked delivered. A payment still pending at the provider is cancelled so the
    customer cannot pay twice. Idempotent."""

    uow: UowFactory
    clock: Clock

    def __call__(self, courier_token: str, *, cash: bool) -> OrderView:
        with self.uow(system=True) as uow:
            found = uow.orders.by_courier_token(courier_token) if 10 <= len(courier_token) <= 64 else None
        if found is None or not found.courier_link_ready():
            raise NotFound("delivery not found")
        now = self.clock.now()
        with self.uow(found.shop_id) as uow:
            order = uow.orders.get(found.id, for_update=True)
            assert order is not None
            if order.status is not OrderStatus.PAID:
                if not cash:
                    raise InvalidOrderState(
                        "the order is not paid yet: confirm the cash received", status=order.status.value
                    )
                if not order.can_pay(now):
                    raise InvalidOrderState(
                        f"this order cannot be paid ({order.status})", status=order.status.value
                    )
                for pending in uow.payments.for_order(order.id):
                    if pending.status is PaymentStatus.PENDING:
                        pending.fail("paid in cash to the courier")
                        uow.payments.save(pending)
                payment = Payment.in_shop(order=order, method=PaymentMethod.CASH, now=now)
                _complete(uow, order, payment, now)
                uow.payments.add(payment)
            order.deliver(now)
            uow.orders.save(order)
            uow.commit()
            return _view(uow, order)


@dataclass(frozen=True)
class StartPayment:
    """The customer chose to pay online: a pending payment and where to pay it."""

    uow: UowFactory
    gateway: PaymentGateway
    clock: Clock
    web_url: str = ""  # the web app, for the order page a transfer's QR code leads to

    def __call__(self, token: str, method: PaymentMethod) -> Payment:
        found = _by_token(self.uow, token)
        now = self.clock.now()
        with self.uow(found.shop_id) as uow:
            order = uow.orders.get(found.id, for_update=True)
            assert order is not None
            shop = _shop(uow, order.shop_id)
            if not order.can_pay(now):
                raise InvalidOrderState(
                    f"this order cannot be paid ({order.status})", status=order.status.value
                )
            if method not in _methods(shop, self.gateway, now):
                raise PaymentUnavailable("this payment method is not available for this shop")
            pending = [
                p
                for p in uow.payments.for_order(order.id)
                if p.status is PaymentStatus.PENDING and p.method is method
            ]
            if pending:
                return pending[0]  # paying again: same checkout
            if method in MANUAL_METHODS:
                # the customer pays the owner directly: no gateway, the units wait longer for the transfer
                payment = Payment.manual(
                    order=order,
                    method=method,
                    now=now,
                    shop=shop,
                    page_url=f"{self.web_url.rstrip('/')}/o/{order.token}",
                )
                if order.extend_hold(now + MANUAL_HOLD):
                    uow.orders.save(order)
            else:
                payment = Payment.online(order=order, method=method, now=now)
                checkout = self.gateway.start(payment, order, shop)
                payment.started(checkout.provider_ref, checkout.checkout_url, checkout.qr_payload)
            uow.payments.add(payment)
            uow.commit()
        return payment


@dataclass(frozen=True)
class ConfirmPayment:
    """The provider's answer (webhook, or the dev sandbox): paid -> sale and receipt; failed -> the
    customer can try again while the order is still held. Idempotent."""

    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        shop_id: UUID,
        payment_id: UUID,
        *,
        paid: bool,
        reason: str = "refused",
        payer: PayerInfo | None = None,
    ) -> Payment:
        now = self.clock.now()
        with self.uow(shop_id) as uow:
            payment = uow.payments.get(payment_id, for_update=True)
            if payment is None:
                raise NotFound("payment not found")
            if payment.status is not PaymentStatus.PENDING:
                return payment  # already answered (provider retries)
            if not paid:
                payment.fail(reason)
                uow.payments.save(payment)
                order = uow.orders.get(payment.order_id, for_update=True)
                if (
                    order is not None
                    and order.created_by is not None  # taken by a vendor: nobody waits at the page to retry
                    and order.status in OPEN_STATUSES
                    and not any(p.status is PaymentStatus.PENDING for p in uow.payments.for_order(order.id))
                ):
                    order.cancel("payment_failed")  # the held units go back to the stock
                    uow.orders.save(order)
                uow.commit()
                return payment
            payment.confirm(now)
            uow.payments.save(payment)
            order = uow.orders.get(payment.order_id, for_update=True)
            assert order is not None
            if payer is not None and payer.known():
                _learn_payer(uow, order, payer)
            if order.status is not OrderStatus.PAID:
                try:
                    _complete(uow, order, payment, now)
                except InsufficientStock as short:
                    # the money is there but the units are not: no sale, the order shows the shortage and
                    # the owner refunds
                    order.paid_out_of_stock(short.shortages, now)
                uow.orders.save(order)
            uow.commit()
        return payment


@dataclass(frozen=True)
class SandboxOutcome:
    """Dev only: the customer plays the provider on the sandbox page."""

    uow: UowFactory
    confirm: ConfirmPayment

    def __call__(self, token: str, payment_id: UUID, *, paid: bool) -> Payment:
        order = _by_token(self.uow, token)
        with self.uow(order.shop_id) as uow:
            payment = uow.payments.get(payment_id)
        if payment is None or payment.order_id != order.id:
            raise NotFound("payment not found")
        return self.confirm(order.shop_id, payment_id, paid=paid, reason="sandbox: refused")


@dataclass(frozen=True)
class GetPaymentQrTarget:
    """Where a QR code on the payment page must lead: the checkout of the order's pending payment, so the
    customer can finish on another device (the phone that holds the wallet)."""

    uow: UowFactory

    def __call__(self, token: str, payment_id: UUID) -> str:
        order = _by_token(self.uow, token)
        with self.uow(order.shop_id) as uow:
            payment = uow.payments.get(payment_id)
        if payment is None or payment.order_id != order.id or not payment.checkout_url:
            raise NotFound("payment not found")
        if payment.status is not PaymentStatus.PENDING:
            raise NotFound("this payment is no longer waiting")
        return payment.qr_payload or payment.checkout_url


@dataclass(frozen=True)
class ExpireOrders:
    """Worker, every minute: open orders past their deadline are closed (inventory gives the units back)."""

    uow: UowFactory
    clock: Clock
    batch: int = 200

    def __call__(self) -> int:
        now = self.clock.now()
        with self.uow(system=True) as uow:
            due = [(o.shop_id, o.id) for o in uow.orders.overdue(now, self.batch)]
        for shop_id, order_id in due:
            with self.uow(shop_id) as uow:
                order = uow.orders.get(order_id, for_update=True)
                pending = [p for p in uow.payments.for_order(order_id) if p.status is PaymentStatus.PENDING]
                if order is None or not order.is_overdue(now) or pending:
                    continue  # paid meanwhile, or a payment is still in progress at the provider
                order.expire(now)
                uow.orders.save(order)
                uow.commit()
        return len(due)


# --- receipts (public) -----------------------------------------------------------------------------------
@dataclass(frozen=True)
class GetReceipt:
    uow: UowFactory

    def __call__(self, token: str) -> tuple[Sale, ShopProfile]:
        with self.uow(system=True) as uow:
            sale = uow.sales.by_token(token) if 10 <= len(token) <= 64 else None
            shop = uow.shops.get(sale.shop_id) if sale else None
        if sale is None:
            raise NotFound("receipt not found")
        return sale, shop or ShopProfile(sale.shop_id)


@dataclass(frozen=True)
class ReceiptPdf:
    get: GetReceipt
    renderer: ReceiptRenderer

    def __call__(self, token: str) -> tuple[Sale, bytes]:
        sale, shop = self.get(token)
        return sale, self.renderer.pdf(sale, shop)


# --- back office -----------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ShopSaleLine:
    variant_id: UUID
    quantity: int
    unit_price: Money | None = None  # None: the catalogue price (a negotiated price otherwise)


@dataclass(frozen=True)
class RecordShopSale:
    """A sale made in the shop (or an order taken by phone/WhatsApp and paid directly to the shop)."""

    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        actor: Actor,
        *,
        lines: list[ShopSaleLine],
        phone: str,
        name: str,
        method: PaymentMethod,
        channel: Channel = Channel.STORE,
        social_handle: str | None = None,
        note: str | None = None,
    ) -> Sale:
        actor.require(Permission.SALE_CREATE)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            shop = _shop(uow, actor.shop_id)
            order_lines = [
                _line(
                    uow.products.by_variant(x.variant_id), x.variant_id, x.quantity, shop, x.unit_price, now
                )
                for x in lines
            ]
            # paid at once and never held: only what is in stock can be sold (nothing is recorded otherwise)
            _ensure_available(uow, order_lines)
            handle = _handle(channel, social_handle)
            customer = customer_for(
                uow, shop, phone=phone, name=name, channel=channel, handle=handle, now=now
            )
            order = Order.in_shop(
                shop_id=actor.shop_id,
                number=order_number(uow.counters.next(actor.shop_id, "order")),
                channel=channel,
                buyer=_buyer(customer, name, channel, handle),
                lines=order_lines,
                currency=shop.currency,  # type: ignore[arg-type]
                now=now,
                vendor_id=actor.user_id,
                note=note,
            )
            payment = Payment.in_shop(order=order, method=method, now=now)
            sale = _complete(uow, order, payment, now)
            uow.orders.add(order)
            uow.payments.add(payment)
            uow.commit()
        return sale


@dataclass(frozen=True)
class StartShopCheckout:
    """A vendor rings up products and quantities, and the customer pays online (wallet, card, Apple Pay or
    QR code): the units are held like an online order. Paid -> a sale and the units leave the stock; the
    payment fails or the time runs out -> the hold is released."""

    uow: UowFactory
    gateway: PaymentGateway
    clock: Clock

    def __call__(
        self,
        actor: Actor,
        *,
        lines: list[ShopSaleLine],
        phone: str,
        name: str,
        channel: Channel = Channel.STORE,
        social_handle: str | None = None,
        note: str | None = None,
        delivery: DeliveryAddress | None = None,
        delivery_option: DeliveryOption = DeliveryOption.STANDARD,
        pay_on_delivery: bool = False,
        courier_phone: str | None = None,
        courier_fee: int | None = None,
        email: str | None = None,
        language: str = "fr",
    ) -> Order:
        actor.require(Permission.SALE_CREATE)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            shop = _shop(uow, actor.shop_id)
            if not _methods(shop, self.gateway, now):
                raise PaymentUnavailable("this shop does not take online payments yet")
            _check_pay_on_delivery(shop, self.gateway, now, pay_on_delivery)
            if pay_on_delivery and (not courier_phone or courier_fee is None):
                raise DomainError(
                    "give the courier's phone and amount before the link", code="COURIER_REQUIRED"
                )
            order_lines = [
                _line(
                    uow.products.by_variant(x.variant_id), x.variant_id, x.quantity, shop, x.unit_price, now
                )
                for x in lines
            ]
            address = clean_email(email)
            handle = _handle(channel, social_handle)
            customer = customer_for(
                uow, shop, phone=phone, name=name, channel=channel, handle=handle, now=now
            )
            order = Order.place(
                shop_id=actor.shop_id,
                number=order_number(uow.counters.next(actor.shop_id, "order")),
                channel=channel,
                buyer=_buyer(customer, name, channel, handle, address),
                lines=order_lines,
                currency=shop.currency,  # type: ignore[arg-type]
                now=now,
                created_by=actor.user_id,
                note=note,
                delivery=delivery,
                delivery_fee=(
                    shop.delivery_fee_for(_subtotal(order_lines, shop), delivery_option) if delivery else None
                ),
                delivery_option=delivery_option,
                delivery_tax_rate=shop.tax_rate,
                pay_on_delivery=pay_on_delivery,
                courier_phone=normalise_phone(courier_phone, shop.country) if courier_phone else None,
                courier_fee=courier_fee if pay_on_delivery else None,
                language=language,
            )
            uow.orders.add(order)
            uow.commit()
        return order


@dataclass(frozen=True)
class ListOrders:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        *,
        status: OrderStatus | None = None,
        channel: Channel | None = None,
        customer_id: UUID | None = None,
        after: UUID | None = None,
        limit: int = 50,
    ) -> list[Order]:
        actor.require(Permission.SALES_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.orders.search(
                status=status, channel=channel, customer_id=customer_id, after=after, limit=page_size(limit)
            )


@dataclass(frozen=True)
class GetOrder:
    uow: UowFactory

    def __call__(self, actor: Actor, order_id: UUID) -> OrderView:
        actor.require(Permission.SALES_READ)
        with self.uow(actor.shop_id) as uow:
            order = uow.orders.get(order_id)
            if order is None:
                raise NotFound("order not found")
            return _view(uow, order)


@dataclass(frozen=True)
class ShipOrder:
    """The owner or a seller gives the carrier and tracking code of a paid order: the customer is emailed by
    the worker (`sales.order.shipped.v1`). Giving the same code again changes nothing."""

    uow: UowFactory
    clock: Clock

    def __call__(
        self, actor: Actor, order_id: UUID, *, carrier: str, tracking_code: str, tracking_url: str | None
    ) -> Order:
        actor.require(Permission.ORDERS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            order = uow.orders.get(order_id, for_update=True)
            if order is None:
                raise NotFound("order not found")
            if order.ship(carrier, tracking_code, tracking_url, self.clock.now()):
                uow.orders.save(order)
                uow.commit()
        return order


@dataclass(frozen=True)
class AssignCourier:
    """Côte d'Ivoire, pay on delivery: who delivers and what they are paid, before the courier's link."""

    uow: UowFactory

    def __call__(self, actor: Actor, order_id: UUID, *, phone: str, fee: int) -> Order:
        actor.require(Permission.ORDERS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            shop = _shop(uow, actor.shop_id)
            order = uow.orders.get(order_id, for_update=True)
            if order is None:
                raise NotFound("order not found")
            order.assign_courier(normalise_phone(phone, shop.country), fee)
            uow.orders.save(order)
            uow.commit()
        return order


@dataclass(frozen=True)
class SettleCourier:
    """The shop paid the courier (outside Gnango): the order no longer shows an amount to hand over."""

    uow: UowFactory
    clock: Clock

    def __call__(self, actor: Actor, order_id: UUID) -> Order:
        actor.require(Permission.ORDERS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            order = uow.orders.get(order_id, for_update=True)
            if order is None:
                raise NotFound("order not found")
            order.settle_courier(self.clock.now())
            uow.orders.save(order)
            uow.commit()
        return order


@dataclass(frozen=True)
class ConfirmManualPayment:
    """The owner checked their PayPal or bank account: the money arrived. The order becomes a sale with its
    receipt, like any paid order."""

    uow: UowFactory
    clock: Clock

    def __call__(self, actor: Actor, order_id: UUID) -> Order:
        actor.require(Permission.ORDERS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            order = uow.orders.get(order_id)
            if order is None:
                raise NotFound("order not found")
            waiting = [
                p
                for p in uow.payments.for_order(order_id)
                if p.status is PaymentStatus.PENDING and p.method in MANUAL_METHODS
            ]
            if not waiting:
                raise InvalidOrderState("no PayPal or bank payment is waiting for this order")
            payment_id = waiting[-1].id  # the way the customer chose last
        ConfirmPayment(self.uow, self.clock)(actor.shop_id, payment_id, paid=True)
        with self.uow(actor.shop_id) as uow:
            for other in waiting[:-1]:  # the customer tried another way too: it is not needed any more
                stale = uow.payments.get(other.id)
                if stale is not None and stale.status is PaymentStatus.PENDING:
                    stale.fail("paid another way")
                    uow.payments.save(stale)
            uow.commit()
            paid = uow.orders.get(order_id)
            assert paid is not None
            return paid


@dataclass(frozen=True)
class CancelOrder:
    uow: UowFactory

    def __call__(self, actor: Actor, order_id: UUID, *, reason: str | None = None) -> Order:
        actor.require(Permission.ORDERS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            order = uow.orders.get(order_id, for_update=True)
            if order is None:
                raise NotFound("order not found")
            pending = [p for p in uow.payments.for_order(order_id) if p.status is PaymentStatus.PENDING]
            if any(p.method not in MANUAL_METHODS for p in pending):
                raise InvalidOrderState("a payment is in progress: wait for its result")
            for payment in pending:  # a transfer the owner is not waiting for any more
                payment.fail("cancelled")
                uow.payments.save(payment)
            order.cancel((reason or "").strip() or "cancelled")
            uow.orders.save(order)
            uow.commit()
        return order


@dataclass(frozen=True)
class ListPayments:
    uow: UowFactory

    def __call__(
        self, actor: Actor, *, status: PaymentStatus | None = None, after: UUID | None = None, limit: int = 50
    ) -> list[Payment]:
        actor.require(Permission.SALES_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.payments.search(status=status, after=after, limit=page_size(limit))


@dataclass(frozen=True)
class ListSales:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        *,
        channel: Channel | None = None,
        customer_id: UUID | None = None,
        after: UUID | None = None,
        limit: int = 50,
    ) -> list[Sale]:
        actor.require(Permission.SALES_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.sales.search(
                channel=channel, customer_id=customer_id, after=after, limit=page_size(limit)
            )


@dataclass(frozen=True)
class GetSale:
    uow: UowFactory

    def __call__(self, actor: Actor, sale_id: UUID) -> Sale:
        actor.require(Permission.SALES_READ)
        with self.uow(actor.shop_id) as uow:
            sale = uow.sales.get(sale_id)
        if sale is None:
            raise NotFound("sale not found")
        return sale

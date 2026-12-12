from __future__ import annotations

from datetime import datetime
from uuid import UUID

from gnango_web.schemas import MoneyModel
from pydantic import BaseModel, Field

from sales.application.orders import OrderView, Storefront
from sales.domain.model import (
    Buyer,
    Channel,
    Customer,
    Order,
    OrderLine,
    OrderStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Sale,
)
from sales.domain.phone import mask_phone


# --- customers -------------------------------------------------------------------------------------------
class Socials(BaseModel):
    """Accounts on social networks (handle without @, page URL or number)."""

    facebook: str | None = Field(default=None, max_length=200)
    instagram: str | None = Field(default=None, max_length=200)
    whatsapp: str | None = Field(default=None, max_length=200)
    tiktok: str | None = Field(default=None, max_length=200)


class CustomerIn(BaseModel):
    phone: str = Field(min_length=4, max_length=30, description="Local or international format")
    name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(None, max_length=200)
    socials: Socials = Field(default_factory=Socials)
    notes: str | None = Field(None, max_length=2000)


class CustomerUpdateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(None, max_length=200)
    socials: Socials = Field(default_factory=Socials)
    notes: str | None = Field(None, max_length=2000)


class CustomerOut(BaseModel):
    id: UUID
    phone: str = Field(description="E.164")
    name: str
    email: str | None
    country: str | None = Field(None, description="ISO country, from the payer's card or wallet")
    city: str | None = None
    socials: Socials
    notes: str | None
    created_at: datetime
    orders_count: int
    total_spent: MoneyModel | None
    first_purchase_at: datetime | None
    last_purchase_at: datetime | None
    version: int

    @classmethod
    def of(cls, c: Customer) -> CustomerOut:
        return cls(
            id=c.id,
            phone=c.phone,
            name=c.name,
            email=c.email,
            country=c.country,
            city=c.city,
            socials=Socials(**c.socials),
            notes=c.notes,
            created_at=c.created_at,
            orders_count=c.orders_count,
            total_spent=MoneyModel.of(c.total_spent),
            first_purchase_at=c.first_purchase_at,
            last_purchase_at=c.last_purchase_at,
            version=c.version,
        )


class AdminCustomerOut(CustomerOut):
    shop_id: UUID
    shop_name: str
    person_id: UUID = Field(description="Same value for the same person in every shop")

    @classmethod
    def of(cls, c: Customer, shop_name: str = "") -> AdminCustomerOut:  # type: ignore[override]
        return cls(
            **CustomerOut.of(c).model_dump(), shop_id=c.shop_id, shop_name=shop_name, person_id=c.person_id
        )


class AdminCustomerDetailOut(AdminCustomerOut):
    other_shops: list[AdminCustomerOut] = Field(description="The same person's records in other shops")


# --- orders ----------------------------------------------------------------------------------------------
class LineOut(BaseModel):
    variant_id: UUID
    product_id: UUID | None
    label: str
    quantity: int
    unit_price: MoneyModel
    total: MoneyModel

    @classmethod
    def of(cls, x: OrderLine) -> LineOut:
        return cls(
            variant_id=x.variant_id,
            product_id=x.product_id,
            label=x.label,
            quantity=x.quantity,
            unit_price=MoneyModel.of(x.unit_price),  # type: ignore[arg-type]
            total=MoneyModel.of(x.total),  # type: ignore[arg-type]
        )


class BuyerOut(BaseModel):
    customer_id: UUID
    name: str
    phone: str
    social_handle: str | None = Field(description="Their account on the order's channel")

    @classmethod
    def of(cls, b: Buyer, *, public: bool = False) -> BuyerOut:
        return cls(
            customer_id=b.customer_id,
            name=b.name,
            phone=mask_phone(b.phone) if public else b.phone,
            social_handle=None if public else b.social_handle,
        )


class PaymentOut(BaseModel):
    id: UUID
    order_id: UUID
    method: PaymentMethod
    status: PaymentStatus
    amount: MoneyModel
    created_at: datetime
    confirmed_at: datetime | None
    checkout_url: str | None = Field(description="Where the customer pays (pending online payments)")
    failure_reason: str | None

    @classmethod
    def of(cls, p: Payment) -> PaymentOut:
        return cls(
            id=p.id,
            order_id=p.order_id,
            method=p.method,
            status=p.status,
            amount=MoneyModel.of(p.amount),  # type: ignore[arg-type]
            created_at=p.created_at,
            confirmed_at=p.confirmed_at,
            checkout_url=p.checkout_url if p.status is PaymentStatus.PENDING else None,
            failure_reason=p.failure_reason,
        )


class SaleOut(BaseModel):
    id: UUID
    order_id: UUID
    order_number: str
    receipt_number: str
    receipt_token: str = Field(
        description="Public receipt: /r/{token}; PDF: /api/v1/public/receipts/{token}/pdf"
    )
    channel: Channel
    buyer: BuyerOut
    lines: list[LineOut]
    total: MoneyModel
    payment_method: PaymentMethod
    paid_at: datetime
    campaign_id: UUID | None
    sold_by: UUID | None

    @classmethod
    def of(cls, s: Sale, *, public: bool = False) -> SaleOut:
        return cls(
            id=s.id,
            order_id=s.order_id,
            order_number=s.order_number,
            receipt_number=s.receipt_number,
            receipt_token=s.token,
            channel=s.channel,
            buyer=BuyerOut.of(s.buyer, public=public),
            lines=[LineOut.of(x) for x in s.lines],
            total=MoneyModel.of(s.total),  # type: ignore[arg-type]
            payment_method=s.payment_method,
            paid_at=s.paid_at,
            campaign_id=None if public else s.campaign_id,
            sold_by=None if public else s.sold_by,
        )


class OrderOut(BaseModel):
    id: UUID
    number: str
    status: OrderStatus
    channel: Channel
    buyer: BuyerOut
    lines: list[LineOut]
    total: MoneyModel
    units: int
    created_at: datetime
    expires_at: datetime | None = Field(description="Payment deadline of an online order")
    paid_at: datetime | None
    campaign_id: UUID | None
    created_by: UUID | None
    note: str | None
    closed_reason: str | None
    shortages: list[dict[str, object]]
    version: int

    @classmethod
    def of(cls, o: Order) -> OrderOut:
        return cls(
            id=o.id,
            number=o.number,
            status=o.status,
            channel=o.channel,
            buyer=BuyerOut.of(o.buyer),
            lines=[LineOut.of(x) for x in o.lines],
            total=MoneyModel.of(o.total),  # type: ignore[arg-type]
            units=o.units,
            created_at=o.created_at,
            expires_at=o.expires_at,
            paid_at=o.paid_at,
            campaign_id=o.campaign_id,
            created_by=o.created_by,
            note=o.note,
            closed_reason=o.closed_reason,
            shortages=o.shortages,
            version=o.version,
        )


class OrderDetailOut(OrderOut):
    payments: list[PaymentOut]
    sale: SaleOut | None

    @classmethod
    def of_view(cls, v: OrderView) -> OrderDetailOut:
        return cls(
            **OrderOut.of(v.order).model_dump(),
            payments=[PaymentOut.of(p) for p in v.payments],
            sale=SaleOut.of(v.sale) if v.sale else None,
        )


class CancelIn(BaseModel):
    reason: str | None = Field(None, max_length=200)


class ShopSaleLineIn(BaseModel):
    variant_id: UUID
    quantity: int = Field(ge=1, le=999)
    unit_price: MoneyModel | None = Field(
        None, description="A negotiated price; default: the catalogue price"
    )


class ShopSaleIn(BaseModel):
    lines: list[ShopSaleLineIn] = Field(min_length=1, max_length=50)
    phone: str = Field(min_length=4, max_length=30)
    name: str = Field(min_length=1, max_length=120)
    method: PaymentMethod = Field(description="cash or mobile_money (received by the shop)")
    channel: Channel = Field(Channel.STORE, description="store, or where the order was taken (whatsapp…)")
    social_handle: str | None = Field(None, max_length=200)
    note: str | None = Field(None, max_length=500)


class ShopCheckoutIn(BaseModel):
    lines: list[ShopSaleLineIn] = Field(min_length=1, max_length=50)
    phone: str = Field(min_length=4, max_length=30)
    name: str = Field(min_length=1, max_length=120)
    channel: Channel = Field(Channel.STORE, description="store, or where the order was taken (whatsapp…)")
    social_handle: str | None = Field(None, max_length=200)
    note: str | None = Field(None, max_length=500)


class ShopCheckoutOut(OrderOut):
    token: str = Field(description="Public token of the payment page `/o/{token}` and its QR code")

    @classmethod
    def of(cls, o: Order) -> ShopCheckoutOut:  # type: ignore[override]
        return cls(**OrderOut.of(o).model_dump(), token=o.token)


# --- public pages ----------------------------------------------------------------------------------------
class ShopPublicOut(BaseModel):
    id: UUID
    name: str
    currency: str | None
    country: str | None


class VariantPublicOut(BaseModel):
    variant_id: UUID
    label: str
    price: MoneyModel | None
    available: bool


class StorefrontOut(BaseModel):
    shop: ShopPublicOut
    product_id: UUID
    name: str
    description: str | None
    brand: str | None
    images: list[str]
    variants: list[VariantPublicOut]
    methods: list[PaymentMethod] = Field(description="Online payment methods of the shop's market")
    max_quantity: int

    @classmethod
    def of(cls, s: Storefront) -> StorefrontOut:
        p = s.product
        return cls(
            shop=ShopPublicOut(
                id=s.shop.shop_id,
                name=s.shop.name,
                currency=s.shop.currency.value if s.shop.currency else None,
                country=s.shop.country,
            ),
            product_id=p.product_id,
            name=p.name,
            description=p.description,
            brand=p.brand,
            images=p.images[:4],
            variants=[
                VariantPublicOut(
                    variant_id=v.variant_id,
                    label=v.label,
                    price=MoneyModel.of(v.price),
                    available=v.available,
                )
                for v in s.variants
            ],
            methods=s.methods,
            max_quantity=s.max_quantity,
        )


class PlaceOrderIn(BaseModel):
    variant_id: UUID
    quantity: int = Field(ge=1, le=999)
    phone: str = Field(min_length=4, max_length=30)
    name: str = Field(min_length=1, max_length=120)
    channel: Channel = Field(description="Where the customer saw the product")
    social_handle: str | None = Field(
        None, max_length=200, description="Required on Facebook, Instagram, TikTok"
    )
    campaign_id: UUID | None = Field(None, description="The `c` parameter of the payment link")


class PublicOrderOut(BaseModel):
    """What the customer sees: no internal ids beyond the order's, phone masked."""

    token: str
    number: str
    status: OrderStatus
    channel: Channel
    shop: ShopPublicOut
    buyer_name: str
    lines: list[LineOut]
    total: MoneyModel
    expires_at: datetime | None
    seconds_left: int | None = Field(
        description="Seconds left to pay, by the server's clock: count down from this, not from expires_at "
        "(the customer's phone clock may be wrong)"
    )
    shortages: list[dict[str, object]]
    methods: list[PaymentMethod]
    payment: PaymentOut | None = Field(description="The latest payment attempt")
    receipt_token: str | None

    @classmethod
    def of(cls, v: OrderView, now: datetime) -> PublicOrderOut:
        o = v.order
        return cls(
            token=o.token,
            number=o.number,
            status=o.status,
            channel=o.channel,
            shop=ShopPublicOut(
                id=v.shop.shop_id,
                name=v.shop.name,
                currency=v.shop.currency.value if v.shop.currency else None,
                country=v.shop.country,
            ),
            buyer_name=o.buyer.name,
            lines=[LineOut.of(x) for x in o.lines],
            total=MoneyModel.of(o.total),  # type: ignore[arg-type]
            expires_at=o.expires_at,
            seconds_left=(
                max(0, int((o.expires_at - now).total_seconds())) if o.expires_at and o.can_pay(now) else None
            ),
            shortages=o.shortages,
            methods=v.methods,
            payment=PaymentOut.of(v.payments[-1]) if v.payments else None,
            receipt_token=v.sale.token if v.sale else None,
        )


class PayIn(BaseModel):
    method: PaymentMethod


class SandboxIn(BaseModel):
    token: str = Field(min_length=10, max_length=64, description="The order's token")
    paid: bool


class ReceiptOut(BaseModel):
    shop: ShopPublicOut
    sale: SaleOut

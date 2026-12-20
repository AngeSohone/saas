from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from gnango_kernel.money import Money
from gnango_web.schemas import MoneyModel
from pydantic import BaseModel, Field

from sales.application.analytics import (
    Analytics,
    CustomerFigure,
    CustomerZones,
    MonthFigures,
    MonthlyReport,
    ProductFigure,
    ZoneFigure,
)
from sales.application.orders import MAX_ONLINE_UNITS, Catalog, OrderView, Storefront
from sales.application.reviews import ProductReviews, ReviewForm
from sales.domain.model import (
    MANUAL_METHODS,
    Buyer,
    Channel,
    ConsentSource,
    Customer,
    DeliveryAddress,
    DeliveryOption,
    Expense,
    ExpenseCategory,
    Order,
    OrderLine,
    OrderStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Review,
    Sale,
    ShopProfile,
    WhatsAppConsent,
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


class NewsIn(BaseModel):
    product_id: UUID = Field(description="The product to announce")


class NewsAudienceOut(BaseModel):
    audience: int = Field(description="Customers of the shop who agreed to receive its news on WhatsApp")


class NewsOut(BaseModel):
    audience: int
    sent: int
    failed: int = Field(description="Messages WhatsApp refused; the others went out")


class WhatsAppConsentIn(BaseModel):
    granted: bool = Field(
        description="true: the customer agreed (told the shop); false: they stopped (STOP) or withdrew"
    )


class CustomerOut(BaseModel):
    id: UUID
    phone: str = Field(description="E.164")
    name: str
    email: str | None
    country: str | None = Field(None, description="ISO country, from the payer's card or wallet")
    city: str | None = None
    socials: Socials
    notes: str | None
    whatsapp_consent: WhatsAppConsent = Field(
        WhatsAppConsent.UNKNOWN,
        description="Marketing messages on WhatsApp only when `granted` (opt-in, per shop)",
    )
    whatsapp_consent_at: datetime | None = None
    whatsapp_consent_source: ConsentSource | None = None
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
            whatsapp_consent=c.whatsapp_consent,
            whatsapp_consent_at=c.whatsapp_consent_at,
            whatsapp_consent_source=c.whatsapp_consent_source,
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
    image: str | None = Field(default=None, description="Thumbnail: the product's first photo")
    tax_rate: Decimal = Field(default=Decimal(0), description="VAT (%) included in the price")
    tax: MoneyModel | None = Field(default=None, description="VAT included in this line's total")

    @classmethod
    def of(cls, x: OrderLine) -> LineOut:
        return cls(
            variant_id=x.variant_id,
            product_id=x.product_id,
            label=x.label,
            quantity=x.quantity,
            unit_price=MoneyModel.of(x.unit_price),  # type: ignore[arg-type]
            total=MoneyModel.of(x.total),  # type: ignore[arg-type]
            image=x.image,
            tax_rate=x.tax_rate,
            tax=MoneyModel.of(x.tax) if x.tax_rate else None,
        )


class BuyerOut(BaseModel):
    customer_id: UUID
    name: str
    phone: str
    social_handle: str | None = Field(description="Their account on the order's channel")
    email: str | None = Field(None, description="Where the order's emails go (Europe)")

    @classmethod
    def of(cls, b: Buyer, *, public: bool = False) -> BuyerOut:
        return cls(
            customer_id=b.customer_id,
            name=b.name,
            phone=mask_phone(b.phone) if public else b.phone,
            social_handle=None if public else b.social_handle,
            email=None if public else b.email,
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
    delivery_fee: MoneyModel | None = Field(None, description="Included in `total`")
    tax: MoneyModel | None = Field(
        None, description="VAT included in `total` (prices include VAT); null: none"
    )
    delivery_option: DeliveryOption = DeliveryOption.STANDARD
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
            delivery_fee=MoneyModel.of(s.delivery_fee),
            tax=MoneyModel.of(s.tax) if not s.tax.is_zero() else None,
            delivery_option=s.delivery_option,
            total=MoneyModel.of(s.total),  # type: ignore[arg-type]
            payment_method=s.payment_method,
            paid_at=s.paid_at,
            campaign_id=None if public else s.campaign_id,
            sold_by=None if public else s.sold_by,
        )


class DeliveryIn(BaseModel):
    line: str = Field(min_length=3, max_length=200, description="Street or district")
    city: str = Field(min_length=1, max_length=120)
    country: str | None = Field(None, min_length=2, max_length=2, description="ISO 3166-1 alpha-2")
    landmark: str | None = Field(None, max_length=200, description="A landmark: near the market, blue gate…")

    def to_domain(self) -> DeliveryAddress:
        return DeliveryAddress.of(
            line=self.line, city=self.city, country=self.country, landmark=self.landmark
        )


class DeliveryOut(DeliveryIn):
    @classmethod
    def of(cls, d: DeliveryAddress | None) -> DeliveryOut | None:
        return cls(line=d.line, city=d.city, country=d.country, landmark=d.landmark) if d else None


class OrderOut(BaseModel):
    id: UUID
    number: str
    status: OrderStatus
    channel: Channel
    buyer: BuyerOut
    lines: list[LineOut]
    subtotal: MoneyModel
    delivery_fee: MoneyModel | None = Field(None, description="Included in `total`")
    tax: MoneyModel | None = Field(
        None, description="VAT included in `total` (prices include VAT); null: none"
    )
    delivery_option: DeliveryOption = DeliveryOption.STANDARD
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
    delivery: DeliveryOut | None = Field(None, description="Where to deliver, when the order is delivered")
    pay_on_delivery: bool = Field(False, description="The customer pays the courier (SPI) on delivery")
    carrier: str | None = Field(None, description="Who delivers, once the order is shipped")
    tracking_code: str | None = None
    tracking_url: str | None = None
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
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
            subtotal=MoneyModel.of(o.subtotal),  # type: ignore[arg-type]
            delivery_fee=MoneyModel.of(o.delivery_fee),
            tax=MoneyModel.of(o.tax) if not o.tax.is_zero() else None,
            delivery_option=o.delivery_option,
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
            delivery=DeliveryOut.of(o.delivery),
            pay_on_delivery=o.pay_on_delivery,
            carrier=o.carrier,
            tracking_code=o.tracking_code,
            tracking_url=o.tracking_url,
            shipped_at=o.shipped_at,
            delivered_at=o.delivered_at,
            version=o.version,
        )


class OrderDetailOut(OrderOut):
    payments: list[PaymentOut]
    sale: SaleOut | None
    courier_token: str | None = Field(
        None, description="The courier's link `/d/{token}`: only once the courier's phone and amount are set"
    )
    courier_phone: str | None = Field(None, description="Where the courier is paid (SPI)")
    courier_fee: MoneyModel | None = Field(None, description="What the shop pays the courier")
    courier_settled_at: datetime | None = Field(None, description="The shop paid the courier")

    @classmethod
    def of_view(cls, v: OrderView) -> OrderDetailOut:
        o = v.order
        return cls(
            **OrderOut.of(o).model_dump(),
            payments=[PaymentOut.of(p) for p in v.payments],
            sale=SaleOut.of(v.sale) if v.sale else None,
            courier_token=o.courier_token if o.courier_link_ready() else None,
            courier_phone=o.courier_phone,
            courier_fee=MoneyModel.of(Money(o.courier_fee, o.currency))
            if o.courier_fee is not None
            else None,
            courier_settled_at=o.courier_settled_at,
        )


class ShipmentIn(BaseModel):
    carrier: str = Field(min_length=1, max_length=60, description="Colissimo, DHL, Chronopost…")
    tracking_code: str = Field(min_length=1, max_length=80)
    tracking_url: str | None = Field(None, max_length=300, description="An https link to follow the parcel")


class CourierIn(BaseModel):
    phone: str = Field(min_length=4, max_length=30, description="The courier's phone: SPI pays them there")
    fee: MoneyModel = Field(description="What the courier is paid for this delivery (before the link)")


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
    delivery: DeliveryIn | None = Field(None, description="Where to deliver, if the order is delivered")
    delivery_option: DeliveryOption = DeliveryOption.STANDARD
    pay_on_delivery: bool = Field(
        False,
        description="The customer pays the courier on delivery (needs `delivery`; where the shop offers it)",
    )
    email: str | None = Field(
        None, max_length=200, description="The customer's email: their order emails (Europe)"
    )
    language: str = Field("fr", pattern="^(fr|en)$", description="The language of the customer's emails")
    courier_phone: str | None = Field(None, max_length=30, description="Required when paid on delivery")
    courier_fee: MoneyModel | None = Field(None, description="Required when paid on delivery")


class ShopCheckoutOut(OrderOut):
    token: str = Field(description="Public token of the payment page `/o/{token}` and its QR code")
    courier_token: str | None = Field(
        None, description="The courier's link `/d/{token}`, when paid on delivery"
    )

    @classmethod
    def of(cls, o: Order) -> ShopCheckoutOut:  # type: ignore[override]
        return cls(
            **OrderOut.of(o).model_dump(),
            token=o.token,
            courier_token=o.courier_token if o.courier_link_ready() else None,
        )


# --- public pages ----------------------------------------------------------------------------------------
class ShopPublicOut(BaseModel):
    id: UUID
    name: str
    currency: str | None
    country: str | None
    logo: str | None = None


class PromoOut(BaseModel):
    """A sale running now on a product (Soldes d'hiver, Black Friday…)."""

    percent: int
    label: str | None = None
    ends_at: datetime | None = None


class VariantPublicOut(BaseModel):
    variant_id: UUID
    label: str
    price: MoneyModel | None = Field(description="What the customer pays now (sale included)")
    compare_at: MoneyModel | None = Field(default=None, description="The price before the sale")
    available: bool


class CatalogItemOut(BaseModel):
    variants: list[VariantPublicOut] = Field(default_factory=list, description="What can go in the cart")
    product_id: UUID
    name: str
    brand: str | None
    image: str | None
    price_from: MoneyModel | None = Field(None, description="Lowest variant price")
    several_prices: bool = Field(False, description="The variants do not all cost the same")
    sale: PromoOut | None = Field(default=None, description="The sale running on this product")
    available: bool
    category_id: UUID | None = None
    rating: float | None = Field(None, description="Average of the visible reviews (1 to 5)")
    review_count: int = 0


class CatalogCategoryOut(BaseModel):
    id: UUID
    name: str
    parent_id: UUID | None = None


class CatalogOut(BaseModel):
    shop: ShopPublicOut
    items: list[CatalogItemOut]
    categories: list[CatalogCategoryOut] = Field(
        default_factory=list, description="Categories holding at least one item (and their parents)"
    )
    methods: list[PaymentMethod] = Field(description="Online payment methods of the shop's market")
    rating: float | None = Field(None, description="Average of the visible reviews of the shop (1 to 5)")
    review_count: int = 0
    max_units: int = Field(MAX_ONLINE_UNITS, description="Units per online order (the cart's limit)")
    delivery_fee: MoneyModel | None = Field(None, description="Charged on top of the products, unless free")
    free_delivery_from: MoneyModel | None = Field(
        None, description="Order amount from which delivery is free"
    )
    express_fee: MoneyModel | None = Field(None, description="Express delivery fee; null: not offered")
    pay_on_delivery: bool = Field(False, description="The customer may pay the courier (SPI) on delivery")
    collects_email: bool = Field(False, description="Ask the customer for an email (Europe)")

    @classmethod
    def of(cls, c: Catalog) -> CatalogOut:
        items = []
        for i in c.items:
            prices = {m.amount_minor for v in i.variants if (m := v.price) is not None}
            items.append(
                CatalogItemOut(
                    product_id=i.product.product_id,
                    name=i.product.name,
                    brand=i.product.brand,
                    image=i.product.images[0] if i.product.images else None,
                    price_from=MoneyModel.of(i.price_from) if i.price_from else None,
                    several_prices=len(prices) > 1,
                    sale=PromoOut(percent=i.sale.percent, label=i.sale.label, ends_at=i.sale.ends_at)
                    if i.sale
                    else None,
                    available=i.available,
                    category_id=i.category.category_id if i.category else None,
                    rating=i.reviews.average if i.reviews else None,
                    review_count=i.reviews.count if i.reviews else 0,
                    variants=[
                        VariantPublicOut(
                            variant_id=v.variant_id,
                            label=v.label,
                            price=MoneyModel.of(v.price),
                            compare_at=MoneyModel.of(v.compare_at) if v.compare_at else None,
                            available=v.available,
                        )
                        for v in i.variants
                    ],
                )
            )
        return cls(
            rating=c.reviews.average if c.reviews else None,
            review_count=c.reviews.count if c.reviews else 0,
            shop=ShopPublicOut(
                id=c.shop.shop_id,
                name=c.shop.name,
                currency=c.shop.currency.value if c.shop.currency else None,
                country=c.shop.country,
                logo=c.shop.logo,
            ),
            items=items,
            categories=[
                CatalogCategoryOut(id=x.category_id, name=x.name, parent_id=x.parent_id) for x in c.categories
            ],
            methods=c.methods,
            max_units=MAX_ONLINE_UNITS,
            delivery_fee=_fee(c.shop.delivery_fee, c.shop),
            free_delivery_from=_fee(c.shop.free_delivery_from, c.shop),
            express_fee=_fee(c.shop.express_fee, c.shop),
            pay_on_delivery=c.shop.offers_pay_on_delivery() and PaymentMethod.SPI in c.methods,
            collects_email=c.shop.collects_email(),
        )


def _fee(amount: int | None, shop: ShopProfile) -> MoneyModel | None:
    return MoneyModel.of(Money(amount, shop.currency)) if amount and shop.currency else None


class StorefrontOut(BaseModel):
    shop: ShopPublicOut
    product_id: UUID
    name: str
    description: str | None
    brand: str | None
    images: list[str]
    video: str | None = Field(None, description="Clip of the product (15 seconds at most)")
    sale: PromoOut | None = Field(default=None, description="The sale running on this product")
    variants: list[VariantPublicOut]
    methods: list[PaymentMethod] = Field(description="Online payment methods of the shop's market")
    max_quantity: int
    delivery_fee: MoneyModel | None = Field(None, description="Charged on top of the products, unless free")
    free_delivery_from: MoneyModel | None = Field(
        None, description="Order amount from which delivery is free"
    )
    express_fee: MoneyModel | None = Field(None, description="Express delivery fee; null: not offered")
    pay_on_delivery: bool = Field(False, description="The customer may pay the courier (SPI) on delivery")
    collects_email: bool = Field(
        False, description="Ask the customer for an email (Europe): their order emails"
    )

    @classmethod
    def of(cls, s: Storefront) -> StorefrontOut:
        p = s.product
        return cls(
            shop=ShopPublicOut(
                id=s.shop.shop_id,
                name=s.shop.name,
                currency=s.shop.currency.value if s.shop.currency else None,
                country=s.shop.country,
                logo=s.shop.logo,
            ),
            product_id=p.product_id,
            name=p.name,
            description=p.description,
            brand=p.brand,
            images=p.images[:4],
            video=p.video,
            sale=PromoOut(percent=s.sale.percent, label=s.sale.label, ends_at=s.sale.ends_at)
            if s.sale
            else None,
            variants=[
                VariantPublicOut(
                    variant_id=v.variant_id,
                    label=v.label,
                    price=MoneyModel.of(v.price),
                    compare_at=MoneyModel.of(v.compare_at) if v.compare_at else None,
                    available=v.available,
                )
                for v in s.variants
            ],
            methods=s.methods,
            max_quantity=s.max_quantity,
            delivery_fee=_fee(s.shop.delivery_fee, s.shop),
            free_delivery_from=_fee(s.shop.free_delivery_from, s.shop),
            express_fee=_fee(s.shop.express_fee, s.shop),
            pay_on_delivery=s.shop.offers_pay_on_delivery() and PaymentMethod.SPI in s.methods,
            collects_email=s.shop.collects_email(),
        )


class ShopRefOut(BaseModel):
    shop_id: UUID
    name: str
    slug: str


class CartLineIn(BaseModel):
    variant_id: UUID
    quantity: int = Field(ge=1, le=999)


class PlaceOrderIn(BaseModel):
    variant_id: UUID | None = Field(None, description="One article (or `lines` for a cart)")
    quantity: int = Field(1, ge=1, le=999)
    lines: list[CartLineIn] | None = Field(None, max_length=20, description="A cart: several articles")
    phone: str = Field(min_length=4, max_length=30)
    name: str = Field(min_length=1, max_length=120)
    channel: Channel = Field(description="Where the customer saw the product")
    social_handle: str | None = Field(
        None, max_length=200, description="Required on Facebook, Instagram, TikTok"
    )
    campaign_id: UUID | None = Field(None, description="The `c` parameter of the payment link")
    delivery: DeliveryIn = Field(description="Where to deliver the order")
    delivery_option: DeliveryOption = Field(
        DeliveryOption.STANDARD, description="`express` only when the shop offers it (see the storefront)"
    )
    whatsapp_consent: bool = Field(
        False, description="The customer ticked: they agree to receive the shop's news on WhatsApp"
    )
    pay_on_delivery: bool = Field(
        False, description="Pay the courier (SPI) on delivery: only where the storefront offers it"
    )
    email: str | None = Field(
        None, max_length=200, description="Required where the storefront says `collects_email` (Europe)"
    )
    language: str = Field("fr", pattern="^(fr|en)$", description="The language of the customer's emails")


def _manual_details(v: OrderView) -> ManualDetailsOut | None:
    last = v.payments[-1] if v.payments else None
    if last is None or last.status is not PaymentStatus.PENDING or last.method not in MANUAL_METHODS:
        return None
    d = v.shop.manual_payments
    if last.method is PaymentMethod.PAYPAL:
        return ManualDetailsOut(reference=v.order.number, paypal=d.get("paypal"))
    bank = d.get("bank") or {}
    return ManualDetailsOut(
        reference=v.order.number,
        holder=bank.get("holder"),
        account=bank.get("account"),
        bic=bank.get("bic"),
        bank_name=bank.get("name"),
    )


class ManualDetailsOut(BaseModel):
    """Where to send the money when the customer chose PayPal or a bank transfer: the owner's details and
    the reference to write on the payment (the order number)."""

    reference: str
    paypal: str | None = Field(default=None, description="PayPal.me link or PayPal email")
    holder: str | None = None
    account: str | None = Field(default=None, description="IBAN or account number")
    bic: str | None = None
    bank_name: str | None = None


class PublicOrderOut(BaseModel):
    """What the customer sees: no internal ids beyond the order's, phone masked."""

    token: str
    number: str
    status: OrderStatus
    channel: Channel
    shop: ShopPublicOut
    buyer_name: str
    lines: list[LineOut]
    delivery_fee: MoneyModel | None = Field(None, description="Included in `total`")
    tax: MoneyModel | None = Field(
        None, description="VAT included in `total` (prices include VAT); null: none"
    )
    delivery_option: DeliveryOption = DeliveryOption.STANDARD
    pay_on_delivery: bool = False
    carrier: str | None = Field(None, description="Who delivers, once the order is shipped")
    tracking_code: str | None = None
    tracking_url: str | None = None
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None
    total: MoneyModel
    expires_at: datetime | None
    seconds_left: int | None = Field(
        description="Seconds left to pay, by the server's clock: count down from this, not from expires_at "
        "(the customer's phone clock may be wrong)"
    )
    shortages: list[dict[str, object]]
    delivery: DeliveryOut | None = None
    methods: list[PaymentMethod]
    payment: PaymentOut | None = Field(description="The latest payment attempt")
    manual_details: ManualDetailsOut | None = Field(
        None, description="Set while a PayPal or bank payment waits for the owner's confirmation"
    )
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
                logo=v.shop.logo,
            ),
            buyer_name=o.buyer.name,
            lines=[LineOut.of(x) for x in o.lines],
            delivery_fee=MoneyModel.of(o.delivery_fee),
            tax=MoneyModel.of(o.tax) if not o.tax.is_zero() else None,
            delivery_option=o.delivery_option,
            pay_on_delivery=o.pay_on_delivery,
            carrier=o.carrier,
            tracking_code=o.tracking_code,
            tracking_url=o.tracking_url,
            shipped_at=o.shipped_at,
            delivered_at=o.delivered_at,
            total=MoneyModel.of(o.total),  # type: ignore[arg-type]
            expires_at=o.expires_at,
            seconds_left=(
                max(0, int((o.expires_at - now).total_seconds())) if o.expires_at and o.can_pay(now) else None
            ),
            shortages=o.shortages,
            delivery=DeliveryOut.of(o.delivery),
            methods=v.methods,
            payment=PaymentOut.of(v.payments[-1]) if v.payments else None,
            manual_details=_manual_details(v),
            receipt_token=v.sale.token if v.sale else None,
        )


class CourierOut(BaseModel):
    """The courier's page: no account, the link is the key. Who to call, where to go, how much to collect."""

    number: str
    status: OrderStatus
    shop_name: str
    customer_name: str
    customer_phone: str
    delivery: DeliveryOut | None
    lines: list[LineOut]
    delivery_fee: MoneyModel | None = Field(None, description="Included in `total`")
    delivery_option: DeliveryOption = DeliveryOption.STANDARD
    tax: MoneyModel | None = None
    total: MoneyModel = Field(description="What the customer pays, delivery fee included")
    note: str | None
    can_pay: bool = Field(description="Waiting for the customer's payment: show the SPI QR code")
    paid_at: datetime | None
    delivered_at: datetime | None = Field(None, description="The courier handed the order over")
    payment_method: PaymentMethod | None = Field(None, description="How it was paid, once paid")

    @classmethod
    def of(cls, v: OrderView, now: datetime) -> CourierOut:
        o = v.order
        return cls(
            number=o.number,
            status=o.status,
            shop_name=v.shop.name,
            customer_name=o.buyer.name,
            customer_phone=o.buyer.phone,
            delivery=DeliveryOut.of(o.delivery),
            lines=[LineOut.of(x) for x in o.lines],
            delivery_fee=MoneyModel.of(o.delivery_fee),
            delivery_option=o.delivery_option,
            tax=MoneyModel.of(o.tax) if not o.tax.is_zero() else None,
            total=MoneyModel.of(o.total),  # type: ignore[arg-type]
            note=o.note,
            can_pay=o.can_pay(now),
            paid_at=o.paid_at,
            delivered_at=o.delivered_at,
            payment_method=next((p.method for p in v.payments if p.status.value == "confirmed"), None),
        )


class DeliveredIn(BaseModel):
    cash: bool = Field(False, description="The courier received the amount in cash from the customer")


class PayIn(BaseModel):
    method: PaymentMethod


class SandboxIn(BaseModel):
    token: str = Field(min_length=10, max_length=64, description="The order's token")
    paid: bool


class ReceiptOut(BaseModel):
    shop: ShopPublicOut
    sale: SaleOut


# --- reviews ---------------------------------------------------------------------------------------------
class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class ReviewOut(BaseModel):
    id: UUID
    author: str
    rating: int
    comment: str | None
    created_at: datetime

    @classmethod
    def of(cls, r: Review) -> ReviewOut:
        return cls(id=r.id, author=r.author, rating=r.rating, comment=r.comment, created_at=r.created_at)


class ProductReviewsOut(BaseModel):
    count: int
    average: float | None = Field(None, description="1 to 5, one decimal; null without review")
    reviews: list[ReviewOut]

    @classmethod
    def of(cls, p: ProductReviews) -> ProductReviewsOut:
        return cls(
            count=p.summary.count, average=p.summary.average, reviews=[ReviewOut.of(r) for r in p.reviews]
        )


class ReviewItemOut(BaseModel):
    product_id: UUID
    name: str
    image: str | None
    review: ReviewOut | None = None


class ReviewFormOut(BaseModel):
    shop: ShopPublicOut
    order_number: str
    items: list[ReviewItemOut]
    shop_review: ReviewOut | None = None

    @classmethod
    def of(cls, f: ReviewForm) -> ReviewFormOut:
        return cls(
            shop=ShopPublicOut(
                id=f.shop.shop_id,
                name=f.shop.name,
                currency=f.shop.currency.value if f.shop.currency else None,
                country=f.shop.country,
                logo=f.shop.logo,
            ),
            order_number=f.order.number,
            shop_review=ReviewOut.of(f.shop_review) if f.shop_review else None,
            items=[
                ReviewItemOut(
                    product_id=i.product_id,
                    name=i.name,
                    image=i.image,
                    review=ReviewOut.of(i.review) if i.review else None,
                )
                for i in f.items
            ],
        )


class ShopReviewOut(ReviewOut):
    product_id: UUID
    product_name: str = Field(description="Empty: a review of the shop itself")
    hidden: bool

    @classmethod
    def of_review(cls, r: Review, product_name: str) -> ShopReviewOut:
        return cls(
            **ReviewOut.of(r).model_dump(),
            product_id=r.product_id,
            product_name=product_name,
            hidden=r.hidden,
        )


class ReviewHideIn(BaseModel):
    hidden: bool


class ReviewHideOut(BaseModel):
    id: UUID
    hidden: bool


# --- analytics -------------------------------------------------------------------------------------------
class ProductFigureOut(BaseModel):
    product_id: UUID | None
    name: str
    image: str | None
    units: int
    revenue: MoneyModel


class DayRevenueOut(BaseModel):
    day: date
    revenue: MoneyModel
    orders: int


class AnalyticsOut(BaseModel):
    start: datetime
    end: datetime
    revenue: MoneyModel = Field(description="Money received in the period, VAT included")
    vat: MoneyModel
    orders: int
    average_basket: MoneyModel
    previous_revenue: MoneyModel = Field(description="The same length of time just before the period")
    days: list[DayRevenueOut]
    top: list[ProductFigureOut] = Field(description="Best sellers by revenue (10)")
    flop: list[ProductFigureOut] = Field(description="Products on sale that sold least (10, unsold first)")

    @classmethod
    def of(cls, a: Analytics) -> AnalyticsOut:
        def fig(f: ProductFigure) -> ProductFigureOut:
            return ProductFigureOut(
                product_id=f.product_id,
                name=f.name,
                image=f.image,
                units=f.units,
                revenue=MoneyModel.of(f.revenue),  # type: ignore[arg-type]
            )

        return cls(
            start=a.start,
            end=a.end,
            revenue=MoneyModel.of(a.revenue),  # type: ignore[arg-type]
            vat=MoneyModel.of(a.vat),  # type: ignore[arg-type]
            orders=a.orders,
            average_basket=MoneyModel.of(a.average_basket),  # type: ignore[arg-type]
            previous_revenue=MoneyModel.of(a.previous_revenue),  # type: ignore[arg-type]
            days=[
                DayRevenueOut(day=d.day, revenue=MoneyModel.of(d.revenue), orders=d.orders)  # type: ignore[arg-type]
                for d in a.days
            ],
            top=[fig(f) for f in a.top],
            flop=[fig(f) for f in a.flop],
        )


def _money(m: Money) -> MoneyModel:
    return MoneyModel.of(m)  # type: ignore[arg-type,return-value]


class MonthFiguresOut(BaseModel):
    month: str = Field(description="YYYY-MM")
    revenue: MoneyModel = Field(description="Received, VAT included")
    vat: MoneyModel
    net_revenue: MoneyModel = Field(description="Revenue without VAT")
    orders: int
    charges: MoneyModel = Field(description="Entered by the owner (rent, salaries, transport…)")
    carts: int = Field(description="Online carts started")
    carts_paid: int
    carts_abandoned: int = Field(description="Expired, cancelled or refused for lack of stock")
    abandoned_value: MoneyModel
    average_cart: MoneyModel
    conversion: float = Field(description="Paid carts / carts started, 0 to 1")

    @classmethod
    def of(cls, m: MonthFigures) -> MonthFiguresOut:
        return cls(
            month=m.month, revenue=_money(m.revenue), vat=_money(m.vat), net_revenue=_money(m.net_revenue),
            orders=m.orders, charges=_money(m.charges), carts=m.carts, carts_paid=m.carts_paid,
            carts_abandoned=m.carts_abandoned, abandoned_value=_money(m.abandoned_value),
            average_cart=_money(m.average_cart), conversion=round(m.conversion, 4),
        )  # fmt: skip


class MonthlyReportOut(BaseModel):
    months: list[MonthFiguresOut]

    @classmethod
    def of(cls, r: MonthlyReport) -> MonthlyReportOut:
        return cls(months=[MonthFiguresOut.of(m) for m in r.months])


class ZoneOut(BaseModel):
    country: str = Field(description="ISO 3166-1 alpha-2, empty when unknown")
    city: str = Field(description="Empty when unknown or when the line is the country's total")
    customers: int
    orders: int
    spent: MoneyModel

    @classmethod
    def of(cls, z: ZoneFigure) -> ZoneOut:
        return cls(
            country=z.country, city=z.city, customers=z.customers, orders=z.orders, spent=_money(z.spent)
        )


class CustomerFigureOut(BaseModel):
    customer_id: UUID
    name: str
    country: str
    city: str
    orders: int
    spent: MoneyModel

    @classmethod
    def of(cls, c: CustomerFigure) -> CustomerFigureOut:
        return cls(
            customer_id=c.customer_id, name=c.name, country=c.country, city=c.city, orders=c.orders,
            spent=_money(c.spent),
        )  # fmt: skip


class CustomerZonesOut(BaseModel):
    start: datetime
    end: datetime
    countries: list[ZoneOut]
    cities: list[ZoneOut]
    top_customers: list[CustomerFigureOut]

    @classmethod
    def of(cls, z: CustomerZones) -> CustomerZonesOut:
        return cls(
            start=z.start, end=z.end, countries=[ZoneOut.of(c) for c in z.countries],
            cities=[ZoneOut.of(c) for c in z.cities],
            top_customers=[CustomerFigureOut.of(c) for c in z.top_customers],
        )  # fmt: skip


class ExpenseIn(BaseModel):
    spent_on: date
    category: ExpenseCategory
    label: str = Field(default="", max_length=120)
    amount_minor: int = Field(gt=0, description="In the shop's currency, minor units")


class ExpenseOut(BaseModel):
    id: UUID
    spent_on: date
    category: ExpenseCategory
    label: str
    amount: MoneyModel

    @classmethod
    def of(cls, e: Expense) -> ExpenseOut:
        return cls(id=e.id, spent_on=e.spent_on, category=e.category, label=e.label, amount=_money(e.amount))

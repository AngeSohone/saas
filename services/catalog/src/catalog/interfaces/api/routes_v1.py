"""catalog-service API v1."""

from __future__ import annotations

import json
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from gnango_kernel.errors import DomainError, NotFound
from gnango_kernel.permissions import Actor, Permission
from gnango_web.auth import require
from gnango_web.http_cache import (
    NO_STORE,
    REVALIDATE,
    SHORT_PRIVATE,
    conditional_json,
    expected_version,
    not_modified,
    strong_etag,
    weak_etag,
)
from gnango_web.pagination import Page, decode_cursor, encode_cursor
from gnango_web.versioning import api_router

from catalog.application import importing as imp
from catalog.application import use_cases as uc
from catalog.application.media import MAX_UPLOAD_BYTES, ImageTooLarge, UploadProductPhoto
from catalog.application.video import MAX_VIDEO_BYTES, MAX_VIDEO_SECONDS, UploadProductVideo, VideoTooLarge
from catalog.interfaces.api.qrcode import MEDIA_TYPES, QrFormat, qr_content, render
from catalog.interfaces.api.schemas import (
    CategoryIn,
    CategoryOut,
    CategoryPatchIn,
    DiscountBulkIn,
    DiscountBulkOut,
    ImportOut,
    ImportRowOut,
    PhotoOut,
    ProductCreateIn,
    ProductOut,
    ProductPatchIn,
    ProviderIn,
    ProviderOut,
    ProviderPatchIn,
    VariantIn,
    VideoOut,
)

router = api_router("v1")
media_router = APIRouter(tags=["media"])
PHOTO_TYPES = ("image/jpeg", "image/png", "image/webp")
VIDEO_TYPES = ("video/mp4", "video/quicktime")
READ = require(Permission.CATALOG_READ)
WRITE = require(Permission.CATALOG_WRITE)


def _uow(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.uow_factory


def _cache(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.product_cache


def _resource(
    request: Request, body: object, version: int, *, status_code: int = 200, location: str | None = None
) -> Response:
    headers = {"Location": location} if location else None
    return conditional_json(
        request,
        body,
        etag=strong_etag(version),
        cache_control=NO_STORE if status_code == 201 else REVALIDATE,
        status_code=status_code,
        headers=headers,
    )


def _page(request: Request, items: list, limit: int, actor: Actor, *, ranked: bool = False) -> Response:  # type: ignore[type-arg]
    """`ranked`: text-search results, best first; they have no next page (refine the query instead)."""
    next_cursor = encode_cursor(items[-1].id) if len(items) == limit and not ranked else None
    page = Page[dict](items=[i.model_dump(mode="json") for i in items], next_cursor=next_cursor)
    etag = weak_etag(actor.shop_id, actor.role, *(f"{i.id}:{i.version}" for i in items), next_cursor)
    return conditional_json(request, page, etag=etag, cache_control=SHORT_PRIVATE)


# --- products --------------------------------------------------------------------------------------------
@router.get("/products", response_model=Page[ProductOut], tags=["products"], summary="Search products")
def list_products(
    request: Request,
    actor: Actor = Depends(READ),
    q: str | None = Query(None, max_length=100),
    category_id: UUID | None = None,
    provider_id: UUID | None = Query(None, description="Products whose main provider is this one"),
    active: bool | None = True,
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=200),
) -> Response:
    products = uc.ListProducts(_uow(request))(
        actor,
        q=q,
        category_id=category_id,
        provider_id=provider_id,
        active=active,
        after=decode_cursor(cursor),
        limit=limit,
    )
    return _page(request, [ProductOut.of(p, actor) for p in products], limit, actor, ranked=bool(q))


@router.post(
    "/products/photos",
    status_code=201,
    response_model=PhotoOut,
    tags=["products"],
    summary="Upload a product photo (raw image body: image/jpeg, image/png or image/webp, at most 10 MB); "
    "returns its URL, to add to the product's images with PATCH /products/{id}",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {t: {"schema": {"type": "string", "format": "binary"}} for t in PHOTO_TYPES},
        }
    },
)
async def upload_photo(request: Request, actor: Actor = Depends(WRITE)) -> Response:
    if request.headers.get("content-type", "").split(";")[0].strip() not in PHOTO_TYPES:
        raise DomainError("send a JPEG, PNG or WebP image", code="INVALID_IMAGE")
    if int(request.headers.get("content-length") or 0) > MAX_UPLOAD_BYTES:
        raise ImageTooLarge("photo larger than 10 MB")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_UPLOAD_BYTES:
            raise ImageTooLarge("photo larger than 10 MB")
    state = request.app.state
    url = await run_in_threadpool(
        UploadProductPhoto(state.media_store, state.normalize_photo, state.uow_factory), actor, bytes(data)
    )
    return Response(PhotoOut(url=url).model_dump_json(), status_code=201, media_type="application/json")


@router.post(
    "/products/videos",
    status_code=201,
    response_model=VideoOut,
    tags=["products"],
    summary=(
        f"Upload a product video (raw body: video/mp4 or video/quicktime, at most {MAX_VIDEO_SECONDS} s "
        f"and {MAX_VIDEO_BYTES // (1024 * 1024)} MB); returns its URL, to set as the product's `video`"
    ),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {t: {"schema": {"type": "string", "format": "binary"}} for t in VIDEO_TYPES},
        }
    },
)
async def upload_video(request: Request, actor: Actor = Depends(WRITE)) -> Response:
    if request.headers.get("content-type", "").split(";")[0].strip() not in VIDEO_TYPES:
        raise DomainError("send an MP4 or MOV video", code="INVALID_VIDEO")
    too_large = f"video larger than {MAX_VIDEO_BYTES // (1024 * 1024)} MB"
    if int(request.headers.get("content-length") or 0) > MAX_VIDEO_BYTES:
        raise VideoTooLarge(too_large)
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_VIDEO_BYTES:
            raise VideoTooLarge(too_large)
    url, seconds = await run_in_threadpool(
        UploadProductVideo(request.app.state.media_store, uow=request.app.state.uow_factory),
        actor,
        bytes(data),
    )
    return Response(
        VideoOut(url=url, duration_seconds=seconds).model_dump_json(),
        status_code=201,
        media_type="application/json",
    )


@router.post(
    "/imports",
    response_model=ImportOut,
    tags=["imports"],
    summary="Import categories, providers and products from a CSV or Excel file (raw body)",
    description=(
        "Send the file as the request body with its name in `filename` (.csv with `;` or `,`, or .xlsx; at "
        "most 10 MB and 2000 rows). Without `apply` nothing is written: the answer is the plan, one row per "
        "line (create / update / skip / error). With `apply=true` the file is imported in one transaction, "
        "and only if it has no error. `kind` (categories, providers, products) is detected from the headers "
        "when omitted; an Excel workbook with the template's sheets imports all of them. `mapping` fixes the "
        "header → field mapping: `{kind: {header: field}}` as JSON."
    ),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def import_catalog(
    request: Request,
    filename: str = Query(min_length=1, max_length=200),
    kind: str | None = Query(default=None, pattern="^(categories|providers|products)$"),
    apply: bool = False,
    mapping: str | None = Query(default=None, max_length=4000),
    actor: Actor = Depends(WRITE),
) -> Response:
    if int(request.headers.get("content-length") or 0) > imp.MAX_FILE_BYTES:
        raise imp.InvalidImportFile("the file is larger than 10 MB")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > imp.MAX_FILE_BYTES:
            raise imp.InvalidImportFile("the file is larger than 10 MB")
    try:
        mappings = json.loads(mapping) if mapping else None
        if mappings is not None and not (
            isinstance(mappings, dict) and all(isinstance(v, dict) for v in mappings.values())
        ):
            raise ValueError
    except ValueError as e:
        raise imp.InvalidImportFile("mapping must be a JSON object {kind: {header: field}}") from e

    def run() -> tuple[imp.Plan, bool]:
        tables = imp.read_tables(filename, bytes(data), kind)
        return imp.ImportCatalog(_uow(request), _cache(request))(
            actor, tables=tables, mappings=mappings, apply=apply
        )

    plan, applied = await run_in_threadpool(run)
    counts: dict[str, dict[str, int]] = {}
    for row in plan.results:
        counts.setdefault(row.kind, {}).setdefault(row.action, 0)
        counts[row.kind][row.action] += 1
    out = ImportOut(
        applied=applied,
        ok=plan.ok,
        errors=plan.errors,
        counts=counts,
        rows=[ImportRowOut(**vars(r)) for r in plan.results],
        mappings=plan.mappings,
        unmapped=plan.unmapped,
        opening_stock=plan.opening_stock,
        fields={k: list(v) for k, v in imp.FIELDS.items()},
    )
    return Response(out.model_dump_json(), media_type="application/json", headers={"Cache-Control": NO_STORE})


@router.post("/products", status_code=201, response_model=ProductOut, tags=["products"])
def create_product(body: ProductCreateIn, request: Request, actor: Actor = Depends(WRITE)) -> Response:
    product = uc.CreateProduct(_uow(request))(
        actor,
        name=body.name,
        variants=[v.to_spec() for v in body.variants],
        category_id=body.category_id,
        brand=body.brand,
        description=body.description,
        unit=body.unit,
        tax_rate=body.tax_rate,
        discount=body.discount.model_dump() if body.discount else None,
        images=body.images,
        provider_id=body.provider_id,
        published=body.published,
        video=body.video,
    )
    return _resource(
        request,
        ProductOut.of(product, actor),
        product.version,
        status_code=201,
        location=f"/api/v1/products/{product.id}",
    )


@router.get(
    "/products/lookup",
    response_model=ProductOut,
    tags=["products"],
    summary="Find by reference or barcode (POS scan)",
)
def lookup_product(
    request: Request, code: str = Query(min_length=1, max_length=128), actor: Actor = Depends(READ)
) -> Response:
    product = uc.LookupProduct(_uow(request))(actor, code)
    return _resource(request, ProductOut.of(product, actor), product.version)


@router.get("/products/{product_id}", response_model=ProductOut, tags=["products"])
def get_product(product_id: UUID, request: Request, actor: Actor = Depends(READ)) -> Response:
    product = uc.GetProduct(_uow(request), _cache(request))(actor, product_id)
    return _resource(request, ProductOut.of(product, actor), product.version)


@router.patch(
    "/products/{product_id}",
    response_model=ProductOut,
    tags=["products"],
    summary="Update product details (requires If-Match)",
)
def patch_product(
    product_id: UUID, body: ProductPatchIn, request: Request, actor: Actor = Depends(WRITE)
) -> Response:
    product = uc.UpdateProduct(_uow(request), _cache(request))(
        actor, product_id, expected_version=expected_version(request), **body.model_dump(exclude_unset=True)
    )
    return _resource(request, ProductOut.of(product, actor), product.version)


@router.put(
    "/products/discounts",
    response_model=DiscountBulkOut,
    tags=["products"],
    summary="Put a sale (Soldes d'hiver, Black Friday…) on many products, or end it with `discount: null`",
)
def set_discounts(body: DiscountBulkIn, request: Request, actor: Actor = Depends(WRITE)) -> DiscountBulkOut:
    count = uc.SetDiscounts(_uow(request), _cache(request))(
        actor,
        product_ids=body.product_ids,
        category_id=body.category_id,
        all_products=body.all_products,
        discount=body.discount.model_dump() if body.discount else None,
    )
    return DiscountBulkOut(updated=count)


@router.delete(
    "/products/{product_id}",
    response_model=ProductOut,
    tags=["products"],
    summary="Archive (requires If-Match)",
)
def archive_product(product_id: UUID, request: Request, actor: Actor = Depends(WRITE)) -> Response:
    product = uc.ArchiveProduct(_uow(request), _cache(request))(
        actor, product_id, expected_version=expected_version(request)
    )
    return _resource(request, ProductOut.of(product, actor), product.version)


@router.post("/products/{product_id}/variants", status_code=201, response_model=ProductOut, tags=["products"])
def add_variant(
    product_id: UUID, body: VariantIn, request: Request, actor: Actor = Depends(WRITE)
) -> Response:
    product = uc.AddVariant(_uow(request), _cache(request))(
        actor, product_id, body.to_spec(), expected_version=expected_version(request)
    )
    return _resource(
        request,
        ProductOut.of(product, actor),
        product.version,
        status_code=201,
        location=f"/api/v1/products/{product.id}",
    )


@router.put("/products/{product_id}/variants/{variant_id}", response_model=ProductOut, tags=["products"])
def update_variant(
    product_id: UUID, variant_id: UUID, body: VariantIn, request: Request, actor: Actor = Depends(WRITE)
) -> Response:
    product = uc.UpdateVariant(_uow(request), _cache(request))(
        actor, product_id, variant_id, body.to_spec(), expected_version=expected_version(request)
    )
    return _resource(request, ProductOut.of(product, actor), product.version)


@router.get(
    "/products/{product_id}/variants/{variant_id}/qrcode",
    tags=["products"],
    summary="QR code image for labels (the variant's QR content, else its SKU)",
    responses={200: {"content": {"image/svg+xml": {}, "image/png": {}}}},
    response_class=Response,
)
def variant_qr_code(
    product_id: UUID,
    variant_id: UUID,
    request: Request,
    actor: Actor = Depends(READ),
    format: QrFormat = QrFormat.SVG,
    scale: int = Query(8, ge=1, le=40, description="Pixels per module"),
) -> Response:
    product = uc.GetProduct(_uow(request), _cache(request))(actor, product_id)
    variant = next((v for v in product.variants if v.id == variant_id), None)
    if variant is None:
        raise NotFound("variant not found")
    content = qr_content(variant)
    etag = weak_etag(product.id, product.version, variant_id, content, format, scale)
    headers = {"ETag": etag, "Cache-Control": "private, max-age=3600"}
    if not_modified(request, etag):
        return Response(status_code=304, headers=headers)
    return Response(render(content, format, scale), media_type=MEDIA_TYPES[format], headers=headers)


# --- categories ------------------------------------------------------------------------------------------
@router.get("/categories", response_model=list[CategoryOut], tags=["categories"])
def list_categories(request: Request, actor: Actor = Depends(READ)) -> Response:
    categories = [CategoryOut.of(c) for c in uc.ListCategories(_uow(request))(actor)]
    etag = weak_etag(actor.shop_id, *(f"{c.id}:{c.version}" for c in categories))
    return conditional_json(request, categories, etag=etag, cache_control=SHORT_PRIVATE)


@router.post("/categories", status_code=201, response_model=CategoryOut, tags=["categories"])
def create_category(body: CategoryIn, request: Request, actor: Actor = Depends(WRITE)) -> Response:
    category = uc.CreateCategory(_uow(request))(
        actor, name=body.name, parent_id=body.parent_id, product_type=body.product_type
    )
    return _resource(
        request,
        CategoryOut.of(category),
        category.version,
        status_code=201,
        location=f"/api/v1/categories/{category.id}",
    )


@router.patch("/categories/{category_id}", response_model=CategoryOut, tags=["categories"])
def rename_category(
    category_id: UUID, body: CategoryPatchIn, request: Request, actor: Actor = Depends(WRITE)
) -> Response:
    category = uc.RenameCategory(_uow(request))(
        actor,
        category_id,
        name=body.name,
        expected_version=expected_version(request),
        product_type=body.product_type,
    )
    return _resource(request, CategoryOut.of(category), category.version)


# --- providers -------------------------------------------------------------------------------------------
@router.get("/providers", response_model=Page[ProviderOut], tags=["providers"])
def list_providers(
    request: Request,
    actor: Actor = Depends(require(Permission.PROVIDERS_READ)),
    q: str | None = Query(None, max_length=100),
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=200),
) -> Response:
    providers = uc.ListProviders(_uow(request))(actor, q=q, after=decode_cursor(cursor), limit=limit)
    return _page(request, [ProviderOut.of(p) for p in providers], limit, actor, ranked=bool(q))


@router.post("/providers", status_code=201, response_model=ProviderOut, tags=["providers"])
def create_provider(
    body: ProviderIn, request: Request, actor: Actor = Depends(require(Permission.PROVIDERS_WRITE))
) -> Response:
    provider = uc.CreateProvider(_uow(request))(actor, **body.model_dump())
    return _resource(
        request,
        ProviderOut.of(provider),
        provider.version,
        status_code=201,
        location=f"/api/v1/providers/{provider.id}",
    )


@router.get("/providers/{provider_id}", response_model=ProviderOut, tags=["providers"])
def get_provider(
    provider_id: UUID, request: Request, actor: Actor = Depends(require(Permission.PROVIDERS_READ))
) -> Response:
    provider = uc.GetProvider(_uow(request))(actor, provider_id)
    return _resource(request, ProviderOut.of(provider), provider.version)


@router.patch("/providers/{provider_id}", response_model=ProviderOut, tags=["providers"])
def patch_provider(
    provider_id: UUID,
    body: ProviderPatchIn,
    request: Request,
    actor: Actor = Depends(require(Permission.PROVIDERS_WRITE)),
) -> Response:
    provider = uc.UpdateProvider(_uow(request))(
        actor, provider_id, expected_version=expected_version(request), **body.model_dump(exclude_unset=True)
    )
    return _resource(request, ProviderOut.of(provider), provider.version)


@media_router.get(
    "/media/{key:path}",
    summary="Public product photos and videos (dev store; production serves them from S3/CDN)",
    responses={200: {"content": {"image/jpeg": {}, "video/mp4": {}}}},
)
def media(key: str, request: Request) -> Response:
    store = request.app.state.media_store
    media_type = "video/mp4" if key.endswith(".mp4") else "image/jpeg"
    # keys are unique per upload: the file never changes
    headers = {"Cache-Control": "public, max-age=31536000, immutable"}
    path = store.path(key) if hasattr(store, "path") else None
    if (
        path is not None
    ):  # a file on disk: FileResponse answers Range requests (partial content), videos need them
        return FileResponse(path, media_type=media_type, headers=headers)
    data = getattr(store, "read", lambda _k: None)(key)
    if data is None:
        raise NotFound("no such file")
    return Response(data, media_type=media_type, headers=headers)

from __future__ import annotations

from gnango_kernel.errors import DomainError


class UpstreamError(DomainError):
    """An external provider (payments, social networks…) failed or refused: the caller may retry later."""

    code = "UPSTREAM_ERROR"


class Unauthenticated(DomainError):
    code = "UNAUTHENTICATED"


class PreconditionRequired(DomainError):
    code = "PRECONDITION_REQUIRED"


class IdempotencyKeyRequired(DomainError):
    code = "IDEMPOTENCY_KEY_REQUIRED"


class IdempotencyInProgress(DomainError):
    code = "IDEMPOTENCY_IN_PROGRESS"


class ShopContextRequired(DomainError):
    code = "SHOP_CONTEXT_REQUIRED"

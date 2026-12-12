"""Domain-level errors shared by every service.

Interfaces translate them to HTTP problems (see gnango_web.problems):
DomainError -> 422, NotFound -> 404, AlreadyExists -> 409, PermissionDenied -> 403,
VersionConflict -> 412.
"""

from __future__ import annotations


class DomainError(Exception):
    """A business rule was violated."""

    code: str = "DOMAIN_RULE_VIOLATED"

    def __init__(self, message: str, *, code: str | None = None, **details: object) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        self.details = details


class NotFound(DomainError):
    code = "NOT_FOUND"


class AlreadyExists(DomainError):
    code = "ALREADY_EXISTS"


class PermissionDenied(DomainError):
    code = "PERMISSION_DENIED"


class VersionConflict(DomainError):
    """The client's version (If-Match) is not the current one."""

    code = "VERSION_CONFLICT"

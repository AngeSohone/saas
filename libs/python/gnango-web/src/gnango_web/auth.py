"""Authentication with Keycloak-issued JWTs, and the shop context set by the API gateway.

The gateway (APISIX) validates the token, resolves the client's `X-Shop-Id` through
account-service `/api/v1/authz` and injects `X-Gnango-Shop-Id` / `X-Gnango-Role`, after stripping
any client-sent `X-Gnango-*` header. Services re-validate the JWT (defense in depth).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import jwt
from fastapi import Depends, Request
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from gnango_kernel.permissions import Actor, Permission, Role

from gnango_web.errors import ShopContextRequired, Unauthenticated

SHOP_HEADER = "X-Gnango-Shop-Id"
ROLE_HEADER = "X-Gnango-Role"


@dataclass(frozen=True)
class Claims:
    subject: UUID
    email: str | None = None
    name: str | None = None
    realm_roles: frozenset[str] = field(default_factory=frozenset)
    email_verified: bool = False

    @property
    def is_admin(self) -> bool:
        return Role.ADMIN.value in self.realm_roles


KeyProvider = Callable[[str], Any]


def jwks_key_provider(url: str) -> KeyProvider:
    client = jwt.PyJWKClient(url, cache_keys=True, lifespan=600)
    return lambda token: client.get_signing_key_from_jwt(token).key


def static_key_provider(public_key: Any) -> KeyProvider:
    return lambda _token: public_key


def dev_key_provider(jwks: KeyProvider, dev_key: KeyProvider) -> KeyProvider:
    """Local development: Keycloak tokens carry a `kid` and are checked against its JWKS; tokens from
    `make dev-token` have none and are checked against the dev public key. Never used outside dev."""

    def provider(token: str) -> Any:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
        except jwt.PyJWTError:
            kid = None
        return jwks(token) if kid else dev_key(token)

    return provider


class JwtTokenVerifier:
    def __init__(
        self,
        issuer: str,
        audience: str,
        key_provider: KeyProvider,
        algorithms: Sequence[str] = ("RS256",),
        leeway_seconds: int = 30,
    ) -> None:
        self._issuer = issuer
        self._audience = audience
        self._key_provider = key_provider
        self._algorithms = list(algorithms)
        self._leeway = leeway_seconds

    def verify(self, token: str) -> Claims:
        try:
            payload = jwt.decode(
                token,
                self._key_provider(token),
                algorithms=self._algorithms,
                audience=self._audience,
                issuer=self._issuer,
                leeway=self._leeway,
                options={"require": ["exp", "iat", "sub", "iss"]},
            )
            subject = UUID(payload["sub"])
        except (jwt.PyJWTError, ValueError) as exc:
            raise Unauthenticated(f"invalid token: {exc}") from exc
        roles = payload.get("realm_access", {}).get("roles", [])
        return Claims(
            subject=subject,
            email=payload.get("email"),
            name=payload.get("name"),
            realm_roles=frozenset(roles),
            email_verified=bool(payload.get("email_verified", False)),
        )


_bearer = HTTPBearer(auto_error=False, description="Keycloak access token")


def current_claims(
    request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)
) -> Claims:
    if credentials is None:
        raise Unauthenticated("missing bearer token")
    claims: Claims = request.app.state.token_verifier.verify(credentials.credentials)
    return claims


# Declared as security schemes so Swagger UI (/docs → Authorize) can send them in local development.
# Behind APISIX, the gateway strips any client value and sets them from account-service /authz.
_shop_header = APIKeyHeader(
    name=SHOP_HEADER,
    auto_error=False,
    scheme_name="GatewayShopId",
    description="Set by the gateway. Local development only: the shop id",
)
_role_header = APIKeyHeader(
    name=ROLE_HEADER,
    auto_error=False,
    scheme_name="GatewayRole",
    description="Set by the gateway. Local development only: owner or vendor",
)


def current_actor(
    claims: Claims = Depends(current_claims),
    shop: str | None = Depends(_shop_header),
    role: str | None = Depends(_role_header),
) -> Actor:
    if not shop or not role:
        raise ShopContextRequired("no shop context: call through the gateway with an X-Shop-Id header")
    try:
        return Actor.for_role(claims.subject, UUID(shop), Role(role))
    except ValueError as exc:
        raise ShopContextRequired(f"invalid shop context: {exc}") from exc


def require(permission: Permission) -> Callable[..., Actor]:
    def dependency(actor: Actor = Depends(current_actor)) -> Actor:
        actor.require(permission)
        return actor

    return dependency

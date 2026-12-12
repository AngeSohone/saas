"""A stand-in for Keycloak: issues RS256 tokens that services verify like real ones."""

from __future__ import annotations

import time
from collections.abc import Iterable
from uuid import UUID

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from gnango_kernel.permissions import Role
from gnango_web.auth import JwtTokenVerifier, static_key_provider

ISSUER = "http://keycloak.test/realms/gnango"
AUDIENCE = "gnango-api"


class TokenFactory:
    def __init__(
        self, issuer: str = ISSUER, audience: str = AUDIENCE, private_key: rsa.RSAPrivateKey | None = None
    ) -> None:
        self.issuer = issuer
        self.audience = audience
        self._key = private_key or rsa.generate_private_key(public_exponent=65537, key_size=2048)

    @property
    def public_key_pem(self) -> str:
        return (
            self._key.public_key()
            .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
            .decode()
        )

    def verifier(self) -> JwtTokenVerifier:
        return JwtTokenVerifier(self.issuer, self.audience, static_key_provider(self._key.public_key()))

    def issue(
        self,
        subject: UUID,
        *,
        email: str = "user-test@example.com",
        name: str = "Awa Diop",
        realm_roles: Iterable[str] = (),
        ttl_seconds: int = 300,
        audience: str | None = None,
        issuer: str | None = None,
    ) -> str:
        now = int(time.time())
        payload = {
            "iss": issuer or self.issuer,
            "aud": audience or self.audience,
            "sub": str(subject),
            "iat": now,
            "exp": now + ttl_seconds,
            "email": email,
            "email_verified": True,
            "name": name,
            "realm_access": {"roles": list(realm_roles)},
        }
        return jwt.encode(payload, self._key, algorithm="RS256")


def auth_headers(
    factory: TokenFactory,
    user_id: UUID,
    *,
    shop_id: UUID | None = None,
    role: Role | None = None,
    email: str = "user-test@example.com",
) -> dict[str, str]:
    """Headers as they arrive at a service from the gateway."""
    headers = {"Authorization": f"Bearer {factory.issue(user_id, email=email)}"}
    if shop_id is not None and role is not None:
        headers["X-Gnango-Shop-Id"] = str(shop_id)
        headers["X-Gnango-Role"] = role.value
    return headers

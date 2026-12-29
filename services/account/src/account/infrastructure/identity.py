"""Creates sign-in accounts in Keycloak (Admin REST API, service account of the `gnango-account` client)."""

from __future__ import annotations

import json
import logging
import secrets
import string
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger(__name__)

_ALPHABET = string.ascii_letters + string.digits


def temporary_password(length: int = 16) -> str:
    """Random, 12+ characters (the realm policy), with at least one letter and one digit."""
    while True:
        pw = "".join(secrets.choice(_ALPHABET) for _ in range(length))
        if any(c.isdigit() for c in pw) and any(c.islower() for c in pw) and any(c.isupper() for c in pw):
            return pw


class KeycloakProvisioner:
    enabled = True

    def __init__(
        self, *, base_url: str, realm: str, client_id: str, client_secret: str, timeout: float = 15
    ) -> None:
        self._base, self._realm = base_url.rstrip("/"), realm
        self._client_id, self._client_secret, self._timeout = client_id, client_secret, timeout

    def provision(self, email: str) -> str | None:
        token = self._token()
        email = email.strip().lower()
        found = self._call(
            "GET", f"/users?{urllib.parse.urlencode({'email': email, 'exact': 'true'})}", token
        )
        if found:
            return None
        password = temporary_password()
        self._call(
            "POST",
            "/users",
            token,
            {
                "username": email,
                "email": email,
                "enabled": True,
                "emailVerified": True,
                "requiredActions": ["UPDATE_PASSWORD"],
                "credentials": [{"type": "password", "value": password, "temporary": True}],
            },
        )
        return password

    def _token(self) -> str:
        data = urllib.parse.urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
            }
        ).encode()
        url = f"{self._base}/realms/{self._realm}/protocol/openid-connect/token"
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=self._timeout) as r:  # noqa: S310
            return str(json.load(r)["access_token"])

    def _call(self, method: str, path: str, token: str, body: dict | None = None) -> list | None:
        req = urllib.request.Request(  # noqa: S310
            f"{self._base}/admin/realms/{self._realm}{path}",
            data=json.dumps(body).encode() if body is not None else None,
            method=method,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:  # noqa: S310
                raw = r.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 409:  # created meanwhile: the account exists
                return [{}]
            if exc.code in (401, 403):
                raise PermissionError(
                    f"Keycloak refused the Admin API call ({exc.code}): the `{self._client_id}` "
                    "client needs the `kc-admin-api` client scope (Keycloak 26.8.2+, added by "
                    "scripts/keycloak_admin_scope.py) and the realm-management roles view-users "
                    "and manage-users"
                ) from exc
            raise
        return json.loads(raw) if raw else None


class NoProvisioner:
    enabled = False

    def provision(self, email: str) -> str | None:
        return None

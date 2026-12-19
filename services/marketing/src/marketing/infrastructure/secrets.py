"""Encryption of the shops' network access tokens at rest (Fernet: AES-128-CBC + HMAC-SHA256).

Several keys can be configured, newest first: new tokens are sealed with the first one, existing ones open
with any, so keys rotate without downtime. In production the keys come from Vault.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

#: Development only. Settings refuse it in any other environment.
DEV_KEY = "bWFya2V0aW5nLWRldi1vbmx5LW5vdC1hLXNlY3JldCE="


class FernetSecretBox:
    def __init__(self, keys: list[str]) -> None:
        if not keys:
            raise ValueError("at least one encryption key is required")
        self._fernet = MultiFernet([Fernet(k.encode()) for k in keys])

    def seal(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode()).decode()

    def open(self, sealed: str) -> str | None:
        """The token, or None when it cannot be read with the configured keys (key removed or changed)."""
        try:
            return self._fernet.decrypt(sealed.encode()).decode()
        except (InvalidToken, ValueError):
            return None

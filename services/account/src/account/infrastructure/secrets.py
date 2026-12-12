"""Encryption of integration secrets at rest (Fernet: AES-128-CBC + HMAC-SHA256, from `cryptography`).

Several keys can be configured, newest first: new secrets are sealed with the first one, existing ones
open with any, so keys rotate without downtime (then `rotate()` re-seals everything with the new key).
In production the keys come from Vault; a Vault Transit adapter can replace this one behind `SecretBox`.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

#: Development only. Settings refuse it in any other environment.
DEV_KEY = "Z25hbmdvLWRldi1vbmx5LW5vdC1hLXNlY3JldC1rZXk="


class SecretUnreadable(Exception):
    """A stored secret cannot be decrypted with the configured keys (wrong or removed key)."""


class FernetSecretBox:
    def __init__(self, keys: list[str]) -> None:
        if not keys:
            raise ValueError("at least one encryption key is required")
        self._fernet = MultiFernet([Fernet(k.encode()) for k in keys])

    def seal(self, plaintext: str) -> bytes:
        return self._fernet.encrypt(plaintext.encode())

    def open(self, ciphertext: bytes) -> str:
        try:
            return self._fernet.decrypt(ciphertext).decode()
        except InvalidToken as exc:
            raise SecretUnreadable("integration secret cannot be decrypted with the configured keys") from exc

    def rotate(self, ciphertext: bytes) -> bytes:
        return self._fernet.rotate(ciphertext)

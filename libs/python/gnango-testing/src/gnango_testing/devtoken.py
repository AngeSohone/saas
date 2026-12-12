"""Local development without Keycloak: `make dev-token` (python -m gnango_testing.devtoken).

Keeps an RSA key in .dev/, writes .dev/jwt.env (JWT_ISSUER + JWT_PUBLIC_KEY_PEM, loaded by compose and
`make run-*`) and prints the headers a request carries after the gateway. Never use outside a laptop.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from uuid import UUID

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from gnango_kernel.permissions import Role

from gnango_testing.tokens import AUDIENCE, TokenFactory, auth_headers

DEV_ISSUER = "http://localhost:8080/realms/gnango"
DEFAULT_USER = UUID("01930000-0000-7000-8000-00000000a0a0")


def _key(path: Path) -> rsa.RSAPrivateKey:
    if path.exists():
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        assert isinstance(key, rsa.RSAPrivateKey)
        return key
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    path.chmod(0o600)
    return key


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default=".dev")
    parser.add_argument("--user", type=UUID, default=DEFAULT_USER)
    parser.add_argument("--email", default="user-test@example.com")
    parser.add_argument("--shop", type=UUID, help="shop id: adds the gateway shop/role headers")
    parser.add_argument("--role", choices=[r.value for r in Role], default=Role.OWNER.value)
    parser.add_argument("--ttl", type=int, default=12 * 3600, help="token lifetime in seconds")
    args = parser.parse_args()

    folder = Path(args.dir)
    factory = TokenFactory(DEV_ISSUER, AUDIENCE, _key(folder / "jwt-dev-key.pem"))
    pem = factory.public_key_pem.strip().replace("\n", "\\n")
    (folder / "jwt.env").write_text(f'JWT_ISSUER={DEV_ISSUER}\nJWT_PUBLIC_KEY_PEM="{pem}"\n')

    headers = auth_headers(factory, args.user, shop_id=args.shop, role=Role(args.role), email=args.email)
    headers["Authorization"] = f"Bearer {factory.issue(args.user, email=args.email, ttl_seconds=args.ttl)}"
    print(json.dumps(headers, indent=2))
    print("\n# curl " + " ".join(f"-H '{k}: {v}'" for k, v in headers.items()) + " ...")


if __name__ == "__main__":
    main()

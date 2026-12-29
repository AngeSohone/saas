"""Let the `gnango-account` client call Keycloak's Admin API again (Keycloak 26.8.2 and later).

Since 26.8.2, Keycloak answers 401 to an Admin API token that lacks the built-in `kc-admin-api`
client scope. Keycloak gives that scope to its own `admin-cli`, not to our clients. Without it,
account cannot create the sign-in of the owners an administrator invites ("owner account not
created" in its log).

`deploy/render/keycloak/realm-gnango.json` already carries the scope, but a realm is imported only
once. This script adds the scope to a realm that already exists. Running it again changes nothing.

Usage:
    KEYCLOAK_URL=https://auth.gnango.com KEYCLOAK_ADMIN=<admin> KEYCLOAK_ADMIN_PASSWORD=<password> \\
    uv run python scripts/keycloak_admin_scope.py [--realm gnango] [--client gnango-account]
"""

from __future__ import annotations

import argparse
import os
import sys

import httpx

SCOPE = "kc-admin-api"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--realm", default="gnango")
    parser.add_argument("--client", default="gnango-account")
    args = parser.parse_args()
    env = os.environ
    base = env.get("KEYCLOAK_URL", "http://localhost:8080").rstrip("/")
    with httpx.Client(base_url=base, timeout=60) as http:
        token = (
            http.post(
                "/realms/master/protocol/openid-connect/token",
                data={
                    "client_id": "admin-cli",
                    "grant_type": "password",
                    "username": env.get("KEYCLOAK_ADMIN", "admin"),
                    "password": env.get("KEYCLOAK_ADMIN_PASSWORD", "admin"),
                },
            )
            .raise_for_status()
            .json()["access_token"]
        )
        http.headers["Authorization"] = f"Bearer {token}"
        api = f"/admin/realms/{args.realm}"
        clients = http.get(f"{api}/clients", params={"clientId": args.client}).raise_for_status().json()
        if not clients:
            print(f"no client {args.client} in realm {args.realm}", file=sys.stderr)
            return 1
        client = clients[0]["id"]
        scopes = {s["name"]: s["id"] for s in http.get(f"{api}/client-scopes").raise_for_status().json()}
        if SCOPE not in scopes:
            print(f"realm {args.realm} has no {SCOPE} scope: Keycloak is older than 26.8.2, nothing to do")
            return 0
        assigned = http.get(f"{api}/clients/{client}/default-client-scopes").raise_for_status().json()
        if any(s["name"] == SCOPE for s in assigned):
            print(f"{args.client} already has {SCOPE}")
            return 0
        http.put(f"{api}/clients/{client}/default-client-scopes/{scopes[SCOPE]}").raise_for_status()
        print(f"{SCOPE} added to {args.client}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

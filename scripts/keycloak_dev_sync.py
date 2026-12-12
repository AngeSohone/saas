"""Apply the dev realm settings to a Keycloak that is already running (the realm file is only imported once).

Idempotent: login theme, French by default, Google button hidden from the sign-in form (Google is offered only
from an invitation link, with kc_idp_hint=google), and the dev users with their realm roles.
Usage: uv run python scripts/keycloak_dev_sync.py   (needs the compose stack: `make up`)
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

BASE = os.environ.get("KEYCLOAK_URL", "http://localhost:8080")
REALM_FILE = Path(__file__).resolve().parents[1] / "keycloak" / "realm-gnango-dev.json"


def main() -> int:
    realm = json.loads(REALM_FILE.read_text())
    with httpx.Client(base_url=BASE, timeout=60) as http:
        token = (
            http.post(
                "/realms/master/protocol/openid-connect/token",
                data={
                    "client_id": "admin-cli",
                    "grant_type": "password",
                    "username": "admin",
                    "password": "admin",
                },  # noqa: E501
            )
            .raise_for_status()
            .json()["access_token"]
        )
        http.headers["Authorization"] = f"Bearer {token}"
        api = f"/admin/realms/{realm['realm']}"

        keys = (
            "loginTheme",
            "displayName",
            "internationalizationEnabled",
            "supportedLocales",
            "defaultLocale",
            "registrationAllowed",
        )
        settings = {k: realm[k] for k in keys if k in realm}
        http.put(api, json=settings).raise_for_status()
        print("realm settings:", ", ".join(settings))

        for idp in realm.get("identityProviders", []):
            current = http.get(f"{api}/identity-provider/instances/{idp['alias']}")
            if current.status_code == 200:
                merged = current.json() | {"hideOnLogin": idp.get("hideOnLogin", False)}
                http.put(f"{api}/identity-provider/instances/{idp['alias']}", json=merged).raise_for_status()
                print(f"identity provider {idp['alias']}: hideOnLogin={merged['hideOnLogin']}")

        roles = {r["name"]: r for r in http.get(f"{api}/roles").raise_for_status().json()}
        for user in realm["users"]:
            lookup = {"username": user["username"], "exact": "true"}
            # pinned id first: a renamed dev user keeps its id (and so its shop memberships)
            by_id = http.get(f"{api}/users/{user['id']}") if user.get("id") else None
            found = [by_id.json()] if by_id is not None and by_id.status_code == 200 else []
            if found and found[0]["username"] != user["username"]:
                profile = {k: user[k] for k in ("username", "email", "firstName", "lastName") if k in user}
                http.put(f"{api}/users/{user['id']}", json={**found[0], **profile}).raise_for_status()
                print(f"renamed {found[0]['username']} -> {user['username']}")
            if not found:
                found = http.get(f"{api}/users", params=lookup).json()
            if not found:
                body = {k: v for k, v in user.items() if k not in ("realmRoles",)}
                http.post(f"{api}/users", json=body).raise_for_status()
                found = http.get(f"{api}/users", params=lookup).json()
                print("created", user["username"])
            user_id = found[0]["id"]
            for cred in user.get("credentials", []):
                http.put(f"{api}/users/{user_id}/reset-password", json=cred).raise_for_status()
            wanted = [roles[r] for r in user.get("realmRoles", []) if r in roles]
            if wanted:
                http.post(f"{api}/users/{user_id}/role-mappings/realm", json=wanted).raise_for_status()
            print(f"user {user['username']}: roles {[r['name'] for r in wanted]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Turn on "Continue with Google / Yahoo" in a running Keycloak (the realm file is only imported once).

Idempotent: run it again after changing a secret. What it sets up in the realm:

* the identity providers `google` and `yahoo` (Yahoo is a generic OpenID Connect provider), enabled and shown
  on the sign-in form next to the e-mail and password fields, which keep working as before;
* the login flow `gnango first broker login`: whoever signs in with Google or Yahoo is matched, by e-mail, to
  the account an administrator created for them and signed in to it straight away. **No account is created by
  this flow**: an e-mail nobody invited is refused (registration stays closed).

Auto-linking trusts the e-mail the provider returns, so only turn on providers that verify addresses (Google
does; Yahoo's OpenID Connect sends `email_verified`).

Usage:
    KEYCLOAK_URL=https://auth.gnango.com KEYCLOAK_ADMIN=<admin> KEYCLOAK_ADMIN_PASSWORD=<password> \\
    GOOGLE_CLIENT_ID=... GOOGLE_CLIENT_SECRET=... YAHOO_CLIENT_ID=... YAHOO_CLIENT_SECRET=... \\
    uv run python scripts/keycloak_sso.py [--realm gnango] [--no-auto-link]

A provider whose id and secret are not both given is left as it is. The redirect URI to register at Google
and Yahoo is `<KEYCLOAK_URL>/realms/<realm>/broker/<google|yahoo>/endpoint`.
"""

from __future__ import annotations

import argparse
import os
import sys

import httpx

FLOW = "gnango first broker login"
DEFAULT_FLOW = "first broker login"  # Keycloak's own: asks the person to confirm the existing account
YAHOO = {
    "issuer": "https://api.login.yahoo.com",
    "authorizationUrl": "https://api.login.yahoo.com/oauth2/request_auth",
    "tokenUrl": "https://api.login.yahoo.com/oauth2/get_token",
    "userInfoUrl": "https://api.login.yahoo.com/openid/v1/userinfo",
    "jwksUrl": "https://api.login.yahoo.com/openid/v1/certs",
    "useJwksUrl": "true",
    "validateSignature": "true",
    "clientAuthMethod": "client_secret_post",
    "pkceEnabled": "true",
    "pkceMethod": "S256",
}


def _flow(http: httpx.Client, api: str) -> None:
    """The flow: find the existing account by e-mail (fail if none), then link it without asking anything."""
    flows = http.get(f"{api}/authentication/flows").raise_for_status().json()
    if not any(f["alias"] == FLOW for f in flows):
        http.post(
            f"{api}/authentication/flows",
            json={
                "alias": FLOW,
                "providerId": "basic-flow",
                "topLevel": True,
                "builtIn": False,
                "description": "Sign in with Google or Yahoo to an existing account (no sign-up)",
            },
        ).raise_for_status()
        print(f"flow created: {FLOW}")
    url = f"{api}/authentication/flows/{FLOW.replace(' ', '%20')}/executions"
    have = {e["providerId"] for e in http.get(url).raise_for_status().json() if "providerId" in e}
    for provider in ("idp-detect-existing-broker-user", "idp-auto-link"):
        if provider not in have:
            http.post(f"{url}/execution", json={"provider": provider}).raise_for_status()
    for execution in http.get(url).raise_for_status().json():
        if execution.get("requirement") != "REQUIRED":
            http.put(url, json={**execution, "requirement": "REQUIRED"}).raise_for_status()
    print(f"flow ready: {FLOW}")


def _provider(http: httpx.Client, api: str, alias: str, client_id: str, secret: str, flow: str) -> None:
    config = {
        "clientId": client_id,
        "clientSecret": secret,
        "defaultScope": "openid email profile",
        "syncMode": "IMPORT",
    }
    body = {
        "alias": alias,
        "displayName": alias.capitalize(),
        "providerId": "google" if alias == "google" else "oidc",
        "enabled": True,
        "trustEmail": True,
        "hideOnLogin": False,
        "firstBrokerLoginFlowAlias": flow,
        "config": config | (YAHOO if alias == "yahoo" else {}),
    }
    url = f"{api}/identity-provider/instances/{alias}"
    if http.get(url).status_code == 200:
        http.put(url, json=body).raise_for_status()
        print(f"provider updated: {alias}")
    else:
        http.post(f"{api}/identity-provider/instances", json=body).raise_for_status()
        print(f"provider created: {alias}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--realm", default="gnango")
    parser.add_argument(
        "--no-auto-link",
        action="store_true",
        help="keep Keycloak's own flow: the person confirms the existing account (password or e-mail link)",
    )
    args = parser.parse_args()
    env = os.environ
    base = env.get("KEYCLOAK_URL", "http://localhost:8080").rstrip("/")
    providers = {
        alias: (env.get(f"{alias.upper()}_CLIENT_ID", ""), env.get(f"{alias.upper()}_CLIENT_SECRET", ""))
        for alias in ("google", "yahoo")
    }
    wanted = {a: v for a, v in providers.items() if all(v)}
    if not wanted:
        print("give GOOGLE_CLIENT_ID/SECRET and/or YAHOO_CLIENT_ID/SECRET", file=sys.stderr)
        return 2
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
        flow = DEFAULT_FLOW if args.no_auto_link else FLOW
        if not args.no_auto_link:
            _flow(http, api)
        for alias, (client_id, secret) in wanted.items():
            _provider(http, api, alias, client_id, secret, flow)
            print(f"  redirect URI to register: {base}/realms/{args.realm}/broker/{alias}/endpoint")
    return 0


if __name__ == "__main__":
    sys.exit(main())

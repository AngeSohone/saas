"""The Keycloak provisioner against a stand-in Keycloak, and the production realm's account client."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from account.infrastructure.identity import KeycloakProvisioner

REALM_FILE = Path(__file__).resolve().parents[4] / "deploy" / "render" / "keycloak" / "realm-gnango.json"


class _Keycloak(BaseHTTPRequestHandler):
    admin_status = 401
    created: list[dict] = []

    def log_message(self, *args: object) -> None:  # quiet
        pass

    def _send(self, status: int, body: object | None = None) -> None:
        raw = json.dumps(body).encode() if body is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        if self.path.endswith("/protocol/openid-connect/token"):
            self._send(200, {"access_token": "token"})
        elif self.admin_status != 200:
            self._send(self.admin_status, {"error": "HTTP 401 Unauthorized"})
        else:
            type(self).created.append(json.loads(body))
            self._send(201)

    def do_GET(self) -> None:
        if self.admin_status != 200:
            self._send(self.admin_status, {"error": "HTTP 401 Unauthorized"})
        else:
            self._send(200, [])


@pytest.fixture
def keycloak() -> Iterator[tuple[str, type[_Keycloak]]]:
    handler = type("Keycloak", (_Keycloak,), {"created": []})
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", handler
    server.shutdown()


def _provisioner(url: str) -> KeycloakProvisioner:
    return KeycloakProvisioner(base_url=url, realm="gnango", client_id="gnango-account", client_secret="s")


def test_an_owner_without_an_account_gets_one_with_a_temporary_password(keycloak):
    url, handler = keycloak
    handler.admin_status = 200
    password = _provisioner(url).provision(" Awa@Example.com ")
    assert password is not None and len(password) >= 12
    assert handler.created[0]["email"] == "awa@example.com"
    assert handler.created[0]["requiredActions"] == ["UPDATE_PASSWORD"]


def test_a_refused_admin_call_says_which_scope_is_missing(keycloak):
    url, handler = keycloak
    handler.admin_status = 401
    with pytest.raises(PermissionError, match="kc-admin-api"):
        _provisioner(url).provision("awa@example.com")


def test_the_production_realm_lets_the_account_client_call_the_admin_api():
    realm = json.loads(REALM_FILE.read_text())
    client = next(c for c in realm["clients"] if c["clientId"] == "gnango-account")
    assert client["serviceAccountsEnabled"] is True
    assert "kc-admin-api" in client["defaultClientScopes"]
    account = next(u for u in realm["users"] if u.get("serviceAccountClientId") == "gnango-account")
    assert {"view-users", "manage-users"} <= set(account["clientRoles"]["realm-management"])

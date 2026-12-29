# Keycloak on Render

`Dockerfile` bakes the Gnango theme (`keycloak/themes/gnango`) and a **clean** realm (`realm-gnango.json`) into the
official Keycloak image: no dev client, no users, no localhost redirects. Build context: the repo root.

Realm placeholders (`${NAME}`) are filled from environment variables at the first start (import runs once, then the
realm lives in the `keycloak` database; later changes to the file do not touch an existing realm):

| Variable | Meaning |
|---|---|
| `WEB_ORIGIN` | public address of the web app (`https://app.example.com`): redirect and web origin of `gnango-web` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USERNAME`, `SMTP_PASSWORD` | password reset and e-mail checks |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `YAHOO_CLIENT_ID`, `YAHOO_CLIENT_SECRET` | optional Google / Yahoo sign-in (the providers ship disabled). On an existing realm use `scripts/keycloak_sso.py` instead: it also installs the flow that links the provider to the account with the same e-mail |

Keycloak settings: `KC_HOSTNAME` (public URL), `KC_DB_URL` (`jdbc:postgresql://<internal-host>:5432/keycloak`),
`KC_DB_USERNAME`, `KC_DB_PASSWORD`, `KC_BOOTSTRAP_ADMIN_USERNAME` / `_PASSWORD`, `PORT=8080`.

## First start

1. Open `https://auth.example.com/admin`, sign in with the bootstrap admin, create a permanent admin, delete the bootstrap one.
2. Create the **platform admin** of Gnango: realm `gnango` → Users → add the user, set a password, then Role mapping → realm role **`admin`**.
3. Check `https://auth.example.com/realms/gnango/.well-known/openid-configuration`: `issuer` must equal the services' `JWT_ISSUER`.

**Account's service account and Keycloak 26.8.2.** Since 26.8.2, the Admin API refuses (401) a token without the
`kc-admin-api` client scope. The realm file gives it to `gnango-account`, which account uses to create the sign-in of
invited owners. A realm imported before this fix lacks it, and account logs "owner account not created". Add the scope
once with `scripts/keycloak_admin_scope.py`; running it again changes nothing.

Realm policy: 5 failed logins lock the account (up to 15 min), passwords need 12 characters and must differ from the username.

## Checked locally (Podman, Postgres 16)

Image builds; realm `gnango` imports on first start; discovery endpoint answers; no user exists; only the `gnango-web`
and `gnango-mobile` clients exist, with the redirects above. Not run on Render.

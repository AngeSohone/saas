# Keycloak (local development)

`compose.yaml` runs Keycloak in dev mode on http://localhost:8080 (admin console: `admin` / `admin`) and imports `realm-gnango-dev.json` the first time it starts.

| Client | Type | Used by |
|---|---|---|
| `gnango-web` | public, authorization code + PKCE | web app on http://localhost:5173 |
| `gnango-mobile` | public, authorization code + PKCE | Expo app (`gnango://` and `exp://` redirects) |
| `gnango-dev` | public, password grant | scripts and tests only; **never in a real realm** |

All three add the `gnango-api` audience that the services require.

**Test users** (password `gnango-dev`): `user-test@example.com` (create a shop to become its owner), `moussa@example.com` (invite him as a vendor). User ids are pinned in the realm file so shop memberships survive a re-import.

**Platform admin:** `admin@gnango.com` / `gnango-admin`, realm role `admin`. Opens the platform console of the web app (payment and social-network integrations). In a real realm admins must use OTP/WebAuthn (docs/architecture/security.md).

**Login theme:** `themes/gnango` (mounted into the container) restyles Keycloak's pages with the Gnango logo, fonts (Poppins, Inter, self-hosted) and colours from `packages/ui-tokens`.

**Apply changes to a running Keycloak:** the realm file is imported only on first start. `make keycloak-sync` applies the theme, languages, the Google button setting and the users (idempotent).

**Google sign-in:** the `google` identity provider is imported disabled. To try it locally:

1. Create an OAuth client in Google Cloud with redirect URI `http://localhost:8080/realms/gnango/broker/google/endpoint`.
2. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` for the keycloak service (they are substituted at import).
3. Enable the provider in the admin console.

Google and Yahoo are **extra ways to sign in, beside the e-mail and password form, which always works**. The providers are shown on Keycloak's sign-in form, and the web app shows "Continuer avec Google / Yahoo" (`kc_idp_hint`) for the ones listed in `VITE_SSO_PROVIDERS`. Sign-in with a provider never creates an account: the flow `gnango first broker login` links it to the existing account with the same e-mail (the one an administrator created) and refuses any other. Set it up on a running Keycloak with `scripts/keycloak_sso.py` (Google and Yahoo ids and secrets in the environment; see its docstring).

Tokens are issued for `http://localhost:8080/realms/gnango`. Services fetch the signing keys from inside the network (`JWKS_URL=http://keycloak:8080/...`), and Keycloak keeps the public issuer through `KC_HOSTNAME`.

The realm file is for local development only: test users, a password-grant client and `sslRequired: external`. The deployed realm is managed with Terraform (see docs/architecture/security.md).

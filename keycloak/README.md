# Keycloak (local development)

`compose.yaml` runs Keycloak in dev mode on http://localhost:8080 (admin console: `admin` / `admin`) and imports `realm-gnango-dev.json` the first time it starts.

| Client | Type | Used by |
|---|---|---|
| `gnango-web` | public, authorization code + PKCE | web app on http://localhost:5173 |
| `gnango-mobile` | public, authorization code + PKCE | Expo app (`gnango://` and `exp://` redirects) |
| `gnango-dev` | public, password grant | scripts and tests only; **never in a real realm** |

All three add the `gnango-api` audience that the services require.

**Test users** (password `gnango-dev`): `user-test@example.com` (create a shop to become its owner), `moussa@example.com` (invite him as a vendor). User ids are pinned in the realm file so shop memberships survive a re-import.

**Platform admin:** `admin@exemple.com` / `admin-gnandev`, realm role `admin`. Opens the platform console of the web app (payment and social-network integrations). In a real realm admins must use OTP/WebAuthn (docs/architecture/security.md).

**Login theme:** `themes/gnango` (mounted into the container) restyles Keycloak's pages with the Gnango logo, fonts (Poppins, Inter, self-hosted) and colours from `packages/ui-tokens`.

**Apply changes to a running Keycloak:** the realm file is imported only on first start. `make keycloak-sync` applies the theme, languages, the Google button setting and the users (idempotent).

**Google sign-in:** the `google` identity provider is imported disabled. To try it locally:

1. Create an OAuth client in Google Cloud with redirect URI `http://localhost:8080/realms/gnango/broker/google/endpoint`.
2. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` for the keycloak service (they are substituted at import).
3. Enable the provider in the admin console.

Google is **offered only from an invitation link**: the provider is hidden on Keycloak's sign-in form (`hideOnLogin`), and the web app shows "Continuer avec Google" (`kc_idp_hint=google`) only on `/invitations/<token>`. Everyone else signs in with their e-mail.

Tokens are issued for `http://localhost:8080/realms/gnango`. Services fetch the signing keys from inside the network (`JWKS_URL=http://keycloak:8080/...`), and Keycloak keeps the public issuer through `KC_HOSTNAME`.

The realm file is for local development only: test users, a password-grant client and `sslRequired: external`. The deployed realm is managed with Terraform (see docs/architecture/security.md).

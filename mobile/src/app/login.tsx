import * as AuthSession from "expo-auth-session";
import * as WebBrowser from "expo-web-browser";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Text, View } from "react-native";

import { Logo } from "@/components/loader";
import { Button, ErrorView, styles } from "@/components/ui";
import { config } from "@/config";
import { SCOPES, useAuth } from "@/lib/auth";
import { colors, spacing } from "@/theme";

WebBrowser.maybeCompleteAuthSession();

export default function Login() {
  const { t } = useTranslation();
  const discovery = AuthSession.useAutoDiscovery(config.oidcIssuer);
  const [error, setError] = useState<unknown>(null);

  return (
    <View style={[styles.center, { backgroundColor: colors.brandSoft, gap: spacing.lg }]}>
      <Logo height={64} />
      <Text style={[styles.subtitle, { textAlign: "center", marginBottom: spacing.xl }]}>{t("auth.subtitle")}</Text>
      <ErrorView error={error} />
      {/* Google is offered only from an invitation link (web); accounts are created by invitation */}
      <SignIn discovery={discovery} title={t("auth.email")} variant="primary" onError={setError} />
    </View>
  );
}

/** One authorization request per sign-in method (Keycloak's `kc_idp_hint` jumps straight to Google). */
function SignIn({
  discovery,
  idpHint,
  title,
  variant,
  onError,
}: {
  discovery: AuthSession.DiscoveryDocument | null;
  idpHint?: string;
  title: string;
  variant: "primary" | "secondary";
  onError: (error: unknown) => void;
}) {
  const { i18n } = useTranslation();
  const auth = useAuth();
  const [pending, setPending] = useState(false);
  const redirectUri = AuthSession.makeRedirectUri({ scheme: "gnango", path: "auth" });
  const [request, response, promptAsync] = AuthSession.useAuthRequest(
    {
      clientId: config.oidcClientId,
      redirectUri,
      scopes: SCOPES,
      usePKCE: true,
      extraParams: { ui_locales: i18n.language, ...(idpHint ? { kc_idp_hint: idpHint } : {}) },
    },
    discovery,
  );

  useEffect(() => {
    if (!response) return;
    if (response.type === "success" && request?.codeVerifier) {
      auth
        .completeSignIn({ code: String(response.params.code), codeVerifier: request.codeVerifier, redirectUri })
        .catch(onError)
        .finally(() => setPending(false));
      return;
    }
    if (response.type === "error") onError(response.error);
    setPending(false);
  }, [response]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <Button
      style={{ alignSelf: "stretch" }}
      variant={variant}
      title={title}
      loading={pending}
      disabled={!request}
      onPress={() => {
        onError(null);
        setPending(true);
        // ephemeral browser session: no shared cookie, so another person can sign in on the same phone
        promptAsync({ preferEphemeralSession: true }).catch((e: unknown) => {
          onError(e);
          setPending(false);
        });
      }}
    />
  );
}

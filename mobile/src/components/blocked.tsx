import Ionicons from "@expo/vector-icons/Ionicons";
import { useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Linking, Text, View } from "react-native";

import { Logo } from "@/components/loader";
import { Button, Card, styles } from "@/components/ui";
import { config } from "@/config";
import { useAuth } from "@/lib/auth";
import { useMySubscription } from "@/lib/queries";
import { useShop } from "@/lib/shop";
import { colors, spacing } from "@/theme";

/** Plan expired or shop suspended: data is kept, the app only explains how to reopen the shop. */
export function BlockedScreen() {
  const { t } = useTranslation();
  const shop = useShop();
  const auth = useAuth();
  const queryClient = useQueryClient();
  const sub = useMySubscription(shop.can("account.shop.read")).data;
  const suspension = sub?.suspension;
  const owner = shop.can("account.billing.manage");
  const renewable = !suspension || suspension.reason === "non_payment";
  const title = suspension ? t("blocked.suspendedTitle") : t("blocked.expiredTitle");
  const body = !suspension ? t("blocked.expiredBody") : suspension.reason === "non_payment" ? t("blocked.nonPayment") : t("blocked.otherBody");

  return (
    <View style={[styles.center, { gap: spacing.lg, backgroundColor: colors.canvas }]}>
      <Logo height={40} />
      <Card style={{ alignSelf: "stretch", alignItems: "center", gap: spacing.md }}>
        <Ionicons name={suspension ? "pause-circle-outline" : "time-outline"} size={44} color={colors.danger} />
        <Text style={[styles.title, { textAlign: "center" }]} accessibilityRole="header">
          {title}
        </Text>
        <Text style={[styles.text, { textAlign: "center" }]}>{body}</Text>
        {suspension?.note && <Text style={[styles.subtitle, { textAlign: "center" }]}>« {suspension.note} »</Text>}
        {renewable &&
          (owner ? (
            <Button title={t("blocked.renew")} onPress={() => void Linking.openURL(`${config.webUrl}/billing`)} />
          ) : (
            <Text style={[styles.subtitle, { textAlign: "center" }]}>{t("blocked.askOwner")}</Text>
          ))}
        <Button
          variant="secondary"
          title={t("blocked.refresh")}
          onPress={() => void queryClient.invalidateQueries({ queryKey: ["authz"] })}
        />
      </Card>
      {shop.memberships.length > 1 && <Text style={styles.subtitle}>{shop.current?.name}</Text>}
      <Button variant="ghost" title={t("auth.logout")} onPress={() => void auth.logout()} />
    </View>
  );
}

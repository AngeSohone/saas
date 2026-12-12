import { useRouter } from "expo-router";
import { useTranslation } from "react-i18next";
import { Text, View } from "react-native";

import { Button, styles } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useShop } from "@/lib/shop";
import { spacing } from "@/theme";

/** Shops are opened by platform admins, who invite the owner; admins reach their console from here. */
export default function NoShop() {
  const { t } = useTranslation();
  const auth = useAuth();
  const shop = useShop();
  const router = useRouter();
  return (
    <View style={[styles.center, { gap: spacing.lg }]}>
      <Text style={styles.title}>{t("auth.noShop")}</Text>
      <Text style={[styles.subtitle, { textAlign: "center" }]}>{t("auth.noShopHint")}</Text>
      {shop.me?.isAdmin && <Button title={t("admin.entry")} onPress={() => router.push("/admin")} />}
      <Button variant={shop.me?.isAdmin ? "secondary" : "primary"} title={t("common.retry")} onPress={shop.reload} />
      <Button variant="ghost" title={t("auth.logout")} onPress={() => void auth.logout()} />
    </View>
  );
}

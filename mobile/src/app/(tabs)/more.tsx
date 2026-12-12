import { useRouter } from "expo-router";
import { useTranslation } from "react-i18next";
import { Pressable, ScrollView, Text, View } from "react-native";

import { PayoutCard, PlanCard } from "@/components/plan";
import { Button, Card, styles } from "@/components/ui";
import i18n, { LANGUAGES } from "@/i18n";
import { useAuth } from "@/lib/auth";
import { useShop } from "@/lib/shop";
import { colors, radius, spacing } from "@/theme";

export default function More() {
  const { t } = useTranslation();
  const auth = useAuth();
  const shop = useShop();
  const router = useRouter();

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      {shop.me?.isAdmin && <Button variant="secondary" title={t("admin.entry")} onPress={() => router.push("/admin")} />}
      <Card>
        <Text style={styles.label}>{t("more.account")}</Text>
        <Text style={styles.text}>{shop.me?.name ?? shop.me?.email}</Text>
        {shop.me?.name && <Text style={styles.subtitle}>{shop.me.email}</Text>}
      </Card>
      <Card>
        <Text style={styles.label}>{shop.memberships.length > 1 ? t("more.switchShop") : t("more.shop")}</Text>
        {shop.memberships.map((m) => {
          const selected = m.shop_id === shop.current?.shop_id;
          return (
            <Pressable
              key={m.shop_id}
              accessibilityRole="radio"
              accessibilityState={{ selected }}
              onPress={() => shop.select(m.shop_id)}
              style={{
                padding: spacing.md,
                borderRadius: radius.md,
                backgroundColor: selected ? colors.brandSoft : "transparent",
              }}
            >
              <Text style={[styles.text, selected && { fontWeight: "700", color: colors.brandDark }]}>{m.name}</Text>
              <Text style={styles.subtitle}>
                {t(`roles.${m.role}`)} · {m.currency}
              </Text>
            </Pressable>
          );
        })}
      </Card>
      <PlanCard />
      <PayoutCard />
      <Card>
        <Text style={styles.label}>{t("more.language")}</Text>
        <View style={styles.row}>
          {LANGUAGES.map((lng) => (
            <Button
              key={lng}
              title={lng.toUpperCase()}
              variant={i18n.language === lng ? "primary" : "secondary"}
              onPress={() => void i18n.changeLanguage(lng)}
            />
          ))}
        </View>
      </Card>
      <Button variant="secondary" title={t("auth.logout")} onPress={() => void auth.logout()} />
    </ScrollView>
  );
}

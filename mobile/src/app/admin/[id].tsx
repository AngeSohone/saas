import type { AdminShop, SuspensionReason } from "@gnango/api-client";
import { Stack, useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ScrollView, Text, View } from "react-native";

import { countryName } from "@/components/country";
import { ShopBadges } from "@/components/shop-badges";
import { Button, Card, ErrorView, Field, Loading, styles } from "@/components/ui";
import { useAdminShop, useReinstateShop, useSuspendShop } from "@/lib/admin";
import { colors, spacing } from "@/theme";

/** Admin: one shop at a glance, and its access (suspend / lift). Plan and payments stay on the web console. */
export default function AdminShopScreen() {
  const { t, i18n } = useTranslation();
  const { id } = useLocalSearchParams<{ id: string }>();
  const shop = useAdminShop(id);
  if (shop.isLoading) return <Loading />;
  if (!shop.data) return <ErrorView error={shop.error} onRetry={() => void shop.refetch()} />;
  const s = shop.data;
  const vat = Number(s.tax_rate);
  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Stack.Screen options={{ title: s.name }} />
      <Card>
        <Text style={styles.subtitle}>
          {countryName(s.country, i18n.language)} · {t(`admin.market.${s.market}`)} · {s.currency} · {t("admin.vat")}{" "}
          {vat > 0 ? t("admin.vatValue", { rate: vat.toLocaleString(i18n.language) }) : t("admin.vatOwner")}
        </Text>
        <ShopBadges shop={s} />
        {s.subscription?.ends_at && (
          <Text style={styles.subtitle}>{t("admin.ends", { date: new Date(s.subscription.ends_at).toLocaleDateString(i18n.language) })}</Text>
        )}
        <Text style={[styles.label, { marginTop: spacing.sm }]}>{t("admin.owners")}</Text>
        {s.owners.map((o) => (
          <Text key={o} style={styles.text}>
            {o}
          </Text>
        ))}
        {s.pending_owner && <Text style={{ color: colors.warning }}>{t("admin.pendingOwner", { email: s.pending_owner })}</Text>}
      </Card>
      <Access key={`${s.subscription?.version}`} shop={s} />
      <Text style={styles.subtitle}>{t("admin.webHint")}</Text>
    </ScrollView>
  );
}

function Access({ shop }: { shop: AdminShop }) {
  const { t, i18n } = useTranslation();
  const suspend = useSuspendShop(shop.id);
  const reinstate = useReinstateShop(shop.id);
  const [reason, setReason] = useState<SuspensionReason>("non_payment");
  const [note, setNote] = useState("");
  const sub = shop.subscription;
  if (!sub) return null;
  const suspension = sub.suspension;
  const state = suspension ? "suspended" : sub.status === "expired" ? "expired" : "open";
  return (
    <Card>
      <Text style={styles.label}>{t("admin.access")}</Text>
      <Text style={[styles.text, { fontWeight: "700", color: state === "open" ? colors.brandDark : colors.danger }]}>
        {t(`admin.state.${state}`)}
      </Text>
      <ErrorView error={suspend.error ?? reinstate.error} />
      {suspension ? (
        <>
          <Text style={styles.subtitle}>
            {t(`admin.reasons.${suspension.reason}`)} · {new Date(suspension.since).toLocaleDateString(i18n.language)}
          </Text>
          {suspension.note && <Text style={styles.text}>« {suspension.note} »</Text>}
          <Text style={styles.subtitle}>{t(`admin.liftHint.${suspension.reason}`)}</Text>
          <Button title={t("admin.reinstate")} loading={reinstate.isPending} onPress={() => reinstate.mutate()} />
        </>
      ) : (
        <>
          {state === "expired" && <Text style={styles.subtitle}>{t("admin.expiredHint")}</Text>}
          <Text style={styles.label}>{t("admin.reason")}</Text>
          <View style={[styles.row, { flexWrap: "wrap" }]}>
            {(["non_payment", "other"] as const).map((r) => (
              <Button key={r} title={t(`admin.reasons.${r}`)} variant={r === reason ? "primary" : "secondary"} onPress={() => setReason(r)} />
            ))}
          </View>
          <Text style={styles.subtitle}>{t(`admin.liftHint.${reason}`)}</Text>
          <Field label={t("admin.note")} value={note} onChangeText={setNote} maxLength={500} multiline />
          <Button
            title={t("admin.suspend")}
            loading={suspend.isPending}
            onPress={() => suspend.mutate({ reason, note: note.trim() || undefined })}
          />
        </>
      )}
    </Card>
  );
}

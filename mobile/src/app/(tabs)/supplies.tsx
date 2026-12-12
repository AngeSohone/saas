import { formatMoney, type Supply, type SupplyStatus } from "@gnango/api-client";
import { Link } from "expo-router";
import { useTranslation } from "react-i18next";
import { FlatList, Pressable, RefreshControl, Text, View } from "react-native";

import { Badge, Empty, ErrorView, Loading, styles } from "@/components/ui";
import { locale } from "@/i18n";
import { useOpenSupplies, useProviderNames } from "@/lib/queries";
import { spacing } from "@/theme";

export const STATUS_TONE: Record<SupplyStatus, "neutral" | "brand" | "warning" | "danger"> = {
  draft: "neutral", ordered: "warning", partially_received: "warning", received: "brand", cancelled: "danger",
};

/** Deliveries waiting to be received. */
export default function Supplies() {
  const { t } = useTranslation();
  const supplies = useOpenSupplies();
  const providers = useProviderNames();

  if (supplies.isLoading) return <Loading />;
  return (
    <View style={styles.screen}>
      <ErrorView error={supplies.error} onRetry={() => void supplies.refetch()} />
      <FlatList
        data={supplies.data ?? []}
        keyExtractor={(s) => s.id}
        contentContainerStyle={{ padding: spacing.lg, flexGrow: 1 }}
        ItemSeparatorComponent={() => <View style={styles.separator} />}
        ListEmptyComponent={<Empty>{t("supplies.empty")}</Empty>}
        refreshControl={<RefreshControl refreshing={supplies.isRefetching} onRefresh={() => void supplies.refetch()} />}
        renderItem={({ item }) => <SupplyRow supply={item} provider={item.provider_id ? providers.get(item.provider_id) : undefined} />}
      />
    </View>
  );
}

function SupplyRow({ supply, provider }: { supply: Supply; provider?: string }) {
  const { t } = useTranslation();
  const remaining = supply.lines.reduce((sum, l) => sum + l.remaining, 0);
  return (
    <Link href={{ pathname: "/supplies/[id]", params: { id: supply.id } }} asChild>
      <Pressable style={{ paddingVertical: spacing.md, gap: spacing.xs }}>
        <View style={styles.row}>
          <Text style={[styles.text, { fontWeight: "600", flex: 1 }]} numberOfLines={1}>
            {provider ?? (supply.provider_id ? "…" : t("supplies.noProvider"))}
          </Text>
          <Badge tone={STATUS_TONE[supply.status]}>{t(`supplies.status.${supply.status}`)}</Badge>
        </View>
        <Text style={styles.subtitle}>
          {[supply.reference, t("supplies.lines", { count: supply.lines.length }), t("supplies.remaining", { count: remaining }), formatMoney(supply.total, locale())]
            .filter(Boolean)
            .join(" · ")}
        </Text>
      </Pressable>
    </Link>
  );
}

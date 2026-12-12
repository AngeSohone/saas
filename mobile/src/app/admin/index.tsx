import { Link, Stack, useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { FlatList, Pressable, Text, View } from "react-native";

import { countryName } from "@/components/country";
import { ShopBadges } from "@/components/shop-badges";
import { Button, Empty, ErrorView, Field, Loading, styles } from "@/components/ui";
import { pageOf, useAdminShops } from "@/lib/admin";
import { spacing } from "@/theme";

/** Platform admins: every shop, 10 per page; opening a shop invites its owner. */
export default function AdminShops() {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  useEffect(() => {
    const id = setTimeout(() => setQuery(q.trim()), 250);
    return () => clearTimeout(id);
  }, [q]);
  useEffect(() => setPage(0), [query]);
  const shops = useAdminShops(query);
  const paged = pageOf(shops.data, page);

  return (
    <View style={styles.screen}>
      <Stack.Screen options={{ title: t("admin.title") }} />
      <View style={{ padding: spacing.lg, gap: spacing.md }}>
        <Button title={t("admin.open")} onPress={() => router.push("/admin/new")} />
        <Field value={q} onChangeText={setQ} placeholder={t("admin.search")} accessibilityLabel={t("admin.search")} autoCapitalize="none" />
        <ErrorView error={shops.error} onRetry={() => void shops.refetch()} />
      </View>
      {shops.isLoading ? (
        <Loading />
      ) : !shops.data?.length ? (
        <Empty>{query ? t("common.noResults") : t("admin.empty")}</Empty>
      ) : (
        <FlatList
          data={paged.items}
          keyExtractor={(s) => s.id}
          contentContainerStyle={{ paddingHorizontal: spacing.lg, paddingBottom: spacing.lg, gap: spacing.sm }}
          renderItem={({ item }) => (
            <Link href={{ pathname: "/admin/[id]", params: { id: item.id } }} asChild>
              <Pressable accessibilityRole="link" style={styles.card}>
                <Text style={[styles.text, { fontWeight: "700" }]}>{item.name}</Text>
                <Text style={styles.subtitle}>
                  {countryName(item.country, i18n.language)} · {item.currency}
                </Text>
                <Text style={styles.subtitle}>
                  {item.owners.length
                    ? item.owners.join(", ")
                    : item.pending_owner
                      ? t("admin.pendingOwner", { email: item.pending_owner })
                      : t("admin.noOwner")}
                </Text>
                <ShopBadges shop={item} />
              </Pressable>
            </Link>
          )}
          ListFooterComponent={
            paged.pages > 1 ? (
              <View style={[styles.row, { justifyContent: "space-between", marginTop: spacing.sm }]}>
                <Button variant="secondary" title={t("admin.previous")} disabled={paged.page === 0} onPress={() => setPage(paged.page - 1)} />
                <Text style={styles.subtitle}>{t("admin.page", { from: paged.from, to: paged.to, total: paged.total })}</Text>
                <Button variant="secondary" title={t("admin.next")} disabled={paged.page >= paged.pages - 1} onPress={() => setPage(paged.page + 1)} />
              </View>
            ) : undefined
          }
        />
      )}
    </View>
  );
}

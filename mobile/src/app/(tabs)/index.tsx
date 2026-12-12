import { PlanBanner } from "@/components/plan";
import { formatMoney, type Product } from "@gnango/api-client";
import { Link } from "expo-router";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { FlatList, Pressable, RefreshControl, Text, View } from "react-native";

import { Empty, ErrorView, Field, Loading, styles } from "@/components/ui";
import { locale } from "@/i18n";
import { useProducts } from "@/lib/queries";
import { useShop } from "@/lib/shop";
import { colors, spacing } from "@/theme";

function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return debounced;
}

export default function Products() {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const products = useProducts(useDebounced(q.trim(), 300));

  return (
    <View style={styles.screen}>
      <View style={{ padding: spacing.lg, paddingBottom: spacing.sm }}>
        <PlanBanner />
        <Field
          placeholder={t("products.searchPlaceholder")}
          accessibilityLabel={t("common.search")}
          value={q}
          onChangeText={setQ}
          autoCorrect={false}
          returnKeyType="search"
          clearButtonMode="while-editing"
        />
      </View>
      <ErrorView error={products.error} onRetry={() => void products.refetch()} />
      {products.isLoading ? (
        <Loading />
      ) : (
        <FlatList
          data={products.data?.items ?? []}
          keyExtractor={(p) => p.id}
          contentContainerStyle={{ paddingHorizontal: spacing.lg, paddingBottom: spacing.xl, flexGrow: 1 }}
          ItemSeparatorComponent={() => <View style={styles.separator} />}
          ListEmptyComponent={<Empty>{q ? t("common.noResults") : t("products.empty")}</Empty>}
          refreshControl={<RefreshControl refreshing={products.isRefetching} onRefresh={() => void products.refetch()} />}
          keyboardDismissMode="on-drag"
          renderItem={({ item }) => <ProductRow product={item} />}
        />
      )}
    </View>
  );
}

function ProductRow({ product }: { product: Product }) {
  const shop = useShop();
  const currency = shop.current?.currency;
  const first = product.variants[0];
  const price = first?.prices.find((p) => p.currency === currency) ?? first?.prices[0];
  return (
    <Link href={{ pathname: "/products/[id]", params: { id: product.id } }} asChild>
      <Pressable style={{ paddingVertical: spacing.md, flexDirection: "row", alignItems: "center", gap: spacing.md }}>
        <View style={{ flex: 1 }}>
          <Text style={[styles.text, { fontWeight: "600" }]} numberOfLines={1}>
            {product.name}
          </Text>
          <Text style={styles.subtitle} numberOfLines={1}>
            {[product.brand, first?.sku, product.variants.length > 1 ? `+${product.variants.length - 1}` : null]
              .filter(Boolean)
              .join(" · ")}
          </Text>
        </View>
        {price && <Text style={{ color: colors.ink, fontVariant: ["tabular-nums"] }}>{formatMoney(price, locale())}</Text>}
      </Pressable>
    </Link>
  );
}

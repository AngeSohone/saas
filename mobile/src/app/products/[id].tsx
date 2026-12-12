import { formatMoney, type Variant } from "@gnango/api-client";
import { Stack, useLocalSearchParams } from "expo-router";
import { useTranslation } from "react-i18next";
import { RefreshControl, ScrollView, Text, View } from "react-native";

import { Badge, Card, ErrorView, Loading, styles } from "@/components/ui";
import { locale } from "@/i18n";
import { useLocations, useProduct, useProvenance, useProviderNames, useVariantStock } from "@/lib/queries";
import { useShop } from "@/lib/shop";
import { colors, spacing } from "@/theme";

export default function ProductScreen() {
  const { t } = useTranslation();
  const { id, variant } = useLocalSearchParams<{ id: string; variant?: string }>();
  const product = useProduct(id);
  const providers = useProviderNames();

  if (product.isLoading) return <Loading />;
  if (!product.data) return <ErrorView error={product.error} onRetry={() => void product.refetch()} />;
  const p = product.data;
  // the scanned variant first
  const variants = [...p.variants].sort((a, b) => Number(b.id === variant) - Number(a.id === variant));

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={product.isRefetching} onRefresh={() => void product.refetch()} />}
    >
      <Stack.Screen options={{ title: p.name }} />
      <View style={{ gap: spacing.xs }}>
        <Text style={styles.title}>{p.name}</Text>
        {p.brand && <Text style={styles.subtitle}>{p.brand}</Text>}
        {p.provider_id && (
          <Text style={styles.subtitle}>
            {t("products.provider")} : <Text style={{ color: colors.brandDark }}>{providers.get(p.provider_id) ?? "…"}</Text>
          </Text>
        )}
      </View>
      {variants.map((v) => (
        <VariantCard key={v.id} variant={v} highlighted={v.id === variant} />
      ))}
    </ScrollView>
  );
}

function VariantCard({ variant, highlighted }: { variant: Variant; highlighted: boolean }) {
  const { t } = useTranslation();
  const shop = useShop();
  const price = variant.prices.find((m) => m.currency === shop.current?.currency) ?? variant.prices[0];
  const attributes = Object.values(variant.attributes).join(" · ");
  return (
    <Card style={highlighted ? { borderColor: colors.brand, borderWidth: 2 } : undefined}>
      <View style={styles.row}>
        <Text style={[styles.text, { fontWeight: "700", flex: 1 }]}>{attributes || variant.sku}</Text>
        {price && <Text style={[styles.text, { fontWeight: "700" }]}>{formatMoney(price, locale())}</Text>}
      </View>
      <Info label={t("products.sku")} value={variant.sku} />
      {variant.barcode && <Info label={t("products.barcode")} value={variant.barcode} />}
      {variant.qr_code && <Info label={t("products.qrCode")} value={variant.qr_code} />}
      {shop.can("inventory.stock.read") && (
        <>
          <StockLine variantId={variant.id} />
          <ProvenanceList variantId={variant.id} />
        </>
      )}
    </Card>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <Text style={styles.subtitle} selectable>
      {label} : <Text style={{ color: colors.ink }}>{value}</Text>
    </Text>
  );
}

function StockLine({ variantId }: { variantId: string }) {
  const { t } = useTranslation();
  const stock = useVariantStock(variantId);
  const locations = useLocations();
  const names = new Map((locations.data ?? []).map((l) => [l.id, l.name]));
  if (stock.isLoading) return null;
  const items = stock.data?.locations ?? [];
  return (
    <View style={{ gap: spacing.xs, marginTop: spacing.sm }}>
      <View style={styles.row}>
        <Text style={styles.label}>
          {t("products.available")} : {stock.data?.available ?? 0}
        </Text>
        {items.some((i) => i.low) && <Badge tone="danger">{t("products.low")}</Badge>}
      </View>
      {items.length > 1 &&
        items.map((i) => (
          <Text key={i.id} style={styles.subtitle}>
            {names.get(i.location_id) ?? "…"} : {i.available}
          </Text>
        ))}
    </View>
  );
}

function ProvenanceList({ variantId }: { variantId: string }) {
  const { t } = useTranslation();
  const provenance = useProvenance(variantId);
  const providers = useProviderNames();
  if (provenance.isLoading) return null;
  const rows = provenance.data ?? [];
  return (
    <View style={{ gap: spacing.xs, marginTop: spacing.sm }}>
      <Text style={styles.label}>{t("products.provenance")}</Text>
      {rows.length === 0 ? (
        <Text style={styles.subtitle}>{t("products.provenanceEmpty")}</Text>
      ) : (
        rows.map((r) => (
          <View key={r.provider_id ?? "none"}>
            <Text style={styles.text}>{r.provider_id ? providers.get(r.provider_id) ?? "…" : t("products.unknownProvider")}</Text>
            <Text style={styles.subtitle}>
              {t("products.received", { count: r.quantity_received, deliveries: r.receptions })} ·{" "}
              {t("products.lastDelivery", { date: new Date(r.last_received_at).toLocaleDateString(locale()) })}
              {r.last_unit_cost ? ` · ${formatMoney(r.last_unit_cost, locale())}` : ""}
            </Text>
          </View>
        ))
      )}
    </View>
  );
}

import type { Country, Currency, Market } from "@gnango/api-client";
import Ionicons from "@expo/vector-icons/Ionicons";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Modal, Pressable, SectionList, Text, TextInput, View } from "react-native";

import { Button, styles } from "@/components/ui";
import { colors, radius, spacing } from "@/theme";

const MARKETS: Market[] = ["uemoa", "europe", "rest_of_world"];

export function countryName(code: string, lng: string): string {
  try {
    return new Intl.DisplayNames([lng], { type: "region" }).of(code) ?? code;
  } catch {
    return code;
  }
}

/** Field that opens a searchable list of countries grouped by market. */
export function CountryPicker({
  countries,
  value,
  onChange,
}: {
  countries: Country[];
  value: string;
  onChange: (country: Country) => void;
}) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const lng = i18n.language;
  const sections = useMemo(() => {
    const needle = q.trim().toLocaleLowerCase(lng);
    return MARKETS.map((market) => ({
      market,
      title: t(`admin.market.${market}`),
      data: countries
        .filter((c) => c.market === market)
        .map((c) => ({ ...c, name: countryName(c.code, lng) }))
        .filter((c) => !needle || c.name.toLocaleLowerCase(lng).includes(needle) || c.code.toLowerCase() === needle)
        .sort((a, b) => a.name.localeCompare(b.name, lng)),
    })).filter((s) => s.data.length);
  }, [countries, q, lng, t]);

  return (
    <View style={{ gap: spacing.xs }}>
      <Text style={styles.label}>{t("admin.country")}</Text>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`${t("admin.country")} : ${countryName(value, lng)}`}
        onPress={() => setOpen(true)}
        style={[styles.input, styles.row, { justifyContent: "space-between" }]}
      >
        <Text style={styles.text}>{countryName(value, lng)}</Text>
        <Ionicons name="chevron-down" size={18} color={colors.muted} />
      </Pressable>
      <Modal visible={open} animationType="slide" presentationStyle="pageSheet" onRequestClose={() => setOpen(false)}>
        <View style={[styles.screen, { padding: spacing.lg, gap: spacing.md }]}>
          <View style={[styles.row, { justifyContent: "space-between" }]}>
            <Text style={styles.title}>{t("admin.chooseCountry")}</Text>
            <Button variant="ghost" title={t("common.cancel")} onPress={() => setOpen(false)} />
          </View>
          <TextInput
            value={q}
            onChangeText={setQ}
            placeholder={t("admin.searchCountry")}
            accessibilityLabel={t("admin.searchCountry")}
            placeholderTextColor={colors.muted}
            autoCorrect={false}
            style={styles.input}
          />
          <SectionList
            sections={sections}
            keyExtractor={(c) => c.code}
            keyboardShouldPersistTaps="handled"
            renderSectionHeader={({ section }) => (
              <Text style={[styles.subtitle, { backgroundColor: colors.canvas, paddingVertical: spacing.xs, fontWeight: "700" }]}>
                {section.title}
              </Text>
            )}
            renderItem={({ item }) => {
              const selected = item.code === value;
              return (
                <Pressable
                  accessibilityRole="radio"
                  accessibilityState={{ selected }}
                  onPress={() => {
                    onChange(item);
                    setOpen(false);
                    setQ("");
                  }}
                  style={{
                    padding: spacing.md,
                    borderRadius: radius.md,
                    backgroundColor: selected ? colors.brandSoft : "transparent",
                    flexDirection: "row",
                    justifyContent: "space-between",
                  }}
                >
                  <Text style={[styles.text, selected && { fontWeight: "700", color: colors.brandDark }]}>{item.name}</Text>
                  <Text style={styles.subtitle}>{item.currency}</Text>
                </Pressable>
              );
            }}
          />
        </View>
      </Modal>
    </View>
  );
}

/** Currency, VAT and payout provider a shop in this country starts with. */
export function CountryRules({ country, currency }: { country: Country; currency: Currency }) {
  const { t, i18n } = useTranslation();
  const vat = Number(country.tax_rate);
  const items = [
    [t("admin.currency"), currency],
    [
      t("admin.vat"),
      vat > 0 ? t("admin.vatValue", { rate: vat.toLocaleString(i18n.language, { maximumFractionDigits: 2 }) }) : t("admin.vatOwner"),
    ],
    [t("admin.payout"), t(`admin.payoutProvider.${country.payout_provider}`)],
  ];
  return (
    <View
      style={{
        flexDirection: "row",
        gap: spacing.sm,
        backgroundColor: colors.canvas,
        borderRadius: radius.md,
        borderWidth: 1,
        borderColor: colors.line,
        padding: spacing.md,
      }}
    >
      {items.map(([label, value]) => (
        <View key={label} style={{ flex: 1 }} accessible accessibilityLabel={`${label} : ${value}`}>
          <Text style={styles.subtitle}>{label}</Text>
          <Text style={[styles.text, { fontWeight: "600" }]}>{value}</Text>
        </View>
      ))}
    </View>
  );
}

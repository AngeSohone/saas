import type { Country, Currency } from "@gnango/api-client";
import { Stack, useRouter } from "expo-router";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { KeyboardAvoidingView, Platform, ScrollView, Share, Text, View } from "react-native";

import { CountryPicker, CountryRules } from "@/components/country";
import { Button, Card, ErrorView, Field, Loading, styles } from "@/components/ui";
import { useCountries, useOpenShop } from "@/lib/admin";
import { colors, radius, spacing } from "@/theme";

/** Admin: open a shop. The country decides the currency, VAT and payout provider (server rules). */
export default function OpenShop() {
  const { t } = useTranslation();
  const router = useRouter();
  const countries = useCountries();
  const create = useOpenShop();
  const [name, setName] = useState("");
  const [country, setCountry] = useState("CI");
  const [currency, setCurrency] = useState<Currency>("XOF");
  const [email, setEmail] = useState("");
  const [days, setDays] = useState("30");
  const profile = countries.data?.find((c) => c.code === country);
  const link = create.data?.invitation_url;

  const pick = (c: Country) => {
    setCountry(c.code);
    setCurrency(c.currency);
  };
  const valid = name.trim() && /\S+@\S+\.\S+/.test(email.trim()) && Number(days) >= 1 && Number(days) <= 365;

  if (link) {
    return (
      <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
        <Stack.Screen options={{ title: t("admin.open") }} />
        <Card>
          <Text style={styles.text}>{t("admin.created")}</Text>
          <Text selectable style={{ backgroundColor: colors.canvas, borderRadius: radius.md, padding: spacing.md, color: colors.ink }}>
            {link}
          </Text>
          <Button title={t("admin.share")} onPress={() => void Share.share({ message: link })} />
          <Button variant="secondary" title={t("admin.done")} onPress={() => router.back()} />
        </Card>
      </ScrollView>
    );
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <Stack.Screen options={{ title: t("admin.open") }} />
      <ScrollView style={styles.screen} contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <Text style={styles.subtitle}>{t("admin.openHint")}</Text>
        <ErrorView error={countries.error ?? create.error} onRetry={countries.error ? () => void countries.refetch() : undefined} />
        <Field label={t("admin.name")} value={name} onChangeText={setName} maxLength={120} />
        {countries.isLoading ? (
          <Loading />
        ) : (
          countries.data && (
            <>
              <CountryPicker countries={countries.data} value={country} onChange={pick} />
              {profile && profile.currencies.length > 1 && (
                <View style={{ gap: spacing.xs }}>
                  <Text style={styles.label}>{t("admin.currency")}</Text>
                  <View style={styles.row}>
                    {profile.currencies.map((c) => (
                      <Button key={c} title={c} variant={c === currency ? "primary" : "secondary"} onPress={() => setCurrency(c)} />
                    ))}
                  </View>
                </View>
              )}
              {profile && <CountryRules country={profile} currency={currency} />}
              <Text style={styles.subtitle}>{t("admin.countryHint")}</Text>
            </>
          )
        )}
        <Field
          label={t("admin.ownerEmail")}
          value={email}
          onChangeText={setEmail}
          keyboardType="email-address"
          autoCapitalize="none"
          autoCorrect={false}
        />
        <Field label={t("admin.trialDays")} value={days} onChangeText={setDays} keyboardType="number-pad" maxLength={3} />
        <Button
          title={t("admin.create")}
          loading={create.isPending}
          disabled={!valid || !profile}
          onPress={() =>
            create.mutate({ name: name.trim(), country, currency, owner_email: email.trim(), trial_days: Number(days) })
          }
        />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

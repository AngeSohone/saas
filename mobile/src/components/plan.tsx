import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Text, View } from "react-native";

import { Button, Card, ErrorView, Field, styles } from "@/components/ui";
import { DISPLAY_FONT } from "@/components/loader";
import { useMySubscription, useSubmitPayoutAccount } from "@/lib/queries";
import { useShop } from "@/lib/shop";
import { colors, radius, spacing } from "@/theme";

const DAY = 86_400_000;
const TONE = {
  trial: { bg: colors.warningSoft, fg: colors.warning },
  active: { bg: colors.brandSoft, fg: colors.brandDark },
  expired: { bg: colors.dangerSoft, fg: colors.danger },
  suspended: { bg: colors.dangerSoft, fg: colors.danger },
} as const;

function Pill({ label, tone }: { label: string; tone: keyof typeof TONE }) {
  return (
    <View style={{ backgroundColor: TONE[tone].bg, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 3 }}>
      <Text style={{ color: TONE[tone].fg, fontSize: 12, fontWeight: "600" }}>{label}</Text>
    </View>
  );
}

function useSubscription() {
  const shop = useShop();
  return useMySubscription(!!shop.current && shop.can("account.shop.read")).data;
}

/** Top of the products tab: demo ending soon, or plan expired. */
export function PlanBanner() {
  const { t } = useTranslation();
  const sub = useSubscription();
  if (!sub) return null;
  const left = sub.ends_at ? Math.ceil((Date.parse(sub.ends_at) - Date.now()) / DAY) : null;
  const expired = sub.status === "expired";
  if (!expired && (sub.status !== "trial" || left === null || left > 7)) return null;
  const tone = TONE[expired ? "expired" : "trial"];
  return (
    <View
      accessibilityRole="alert"
      style={{ backgroundColor: tone.bg, borderRadius: radius.md, padding: spacing.md, marginBottom: spacing.md }}
    >
      <Text style={{ color: tone.fg }}>
        {expired ? t("plan.expired") : t("plan.trialEnding", { count: Math.max(left ?? 0, 0) })}
      </Text>
    </View>
  );
}

/** More tab: plan, period and included options (read-only). */
export function PlanCard() {
  const { t, i18n } = useTranslation();
  const sub = useSubscription();
  if (!sub) return null;
  return (
    <Card>
      <View style={[styles.row, { justifyContent: "space-between", alignItems: "center" }]}>
        <Text style={styles.label}>{t("plan.title")}</Text>
        <Pill label={t(`plan.status.${sub.status}`)} tone={sub.status} />
      </View>
      <Text style={{ fontFamily: DISPLAY_FONT, fontSize: 22, color: colors.ink, marginTop: spacing.xs }}>
        {t(`plan.plans.${sub.plan}`)}
      </Text>
      {sub.ends_at && (
        <Text style={styles.subtitle}>
          {t("plan.until", { date: new Date(sub.ends_at).toLocaleDateString(i18n.language) })}
        </Text>
      )}
      <Text style={[styles.label, { marginTop: spacing.md }]}>{t("plan.included")}</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: spacing.xs }}>
        {sub.features.map((f) => (
          <Pill key={f} label={t(`plan.features.${f.replace(".", "_")}`)} tone="active" />
        ))}
      </View>
    </Card>
  );
}

type Sub = NonNullable<ReturnType<typeof useMySubscription>["data"]>;

/** More tab, owners: where Gnango pays the shop (checked by Gnango before payouts start). */
export function PayoutCard() {
  const shop = useShop();
  const sub = useSubscription();
  if (!sub || !shop.can("account.payouts.manage")) return null;
  return <PayoutForm key={sub.version} sub={sub} />;
}

function PayoutForm({ sub }: { sub: Sub }) {
  const { t, i18n } = useTranslation();
  const submit = useSubmitPayoutAccount();
  const p = sub.payments;
  const spi = p.provider === "spi";
  const saved = (spi ? p.spi_merchant_id : p.stripe_account_id) ?? "";
  const enabled = spi ? p.spi_enabled : p.stripe_enabled;
  const pending = spi ? p.spi_pending : p.stripe_pending;
  const [value, setValue] = useState(saved);
  const changed = value.trim() !== saved;
  const state = enabled ? "active" : pending ? "pending" : "none";
  const tone = ({ active: "active", pending: "trial", none: "expired" } as const)[state];
  return (
    <Card>
      <View style={[styles.row, { justifyContent: "space-between" }]}>
        <Text style={styles.label}>{t("payout.title")}</Text>
        <Pill label={t(`payout.state.${state}`)} tone={tone} />
      </View>
      <Text style={styles.subtitle}>{t(spi ? "payout.spiHint" : "payout.stripeHint")}</Text>
      {pending && p.submitted_at && (
        <Text style={{ color: colors.warning }}>
          {t("payout.pendingBody", { date: new Date(p.submitted_at).toLocaleDateString(i18n.language) })}
        </Text>
      )}
      <Field
        label={t(spi ? "payout.spiLabel" : "payout.stripeLabel")}
        value={value}
        onChangeText={setValue}
        autoCapitalize="none"
        autoCorrect={false}
        placeholder={spi ? "MERCH-CI-0042" : "acct_1A2b3C4d5E6f"}
      />
      {enabled && changed && <Text style={[styles.subtitle, { color: colors.warning }]}>{t("payout.changeWarning")}</Text>}
      <ErrorView error={submit.error} />
      <Button
        title={t(saved ? "payout.update" : "payout.submit")}
        loading={submit.isPending}
        disabled={!value.trim() || !changed}
        onPress={() => submit.mutate({ version: sub.version, accountId: value.trim() })}
      />
      {submit.isSuccess && !changed && <Text style={styles.subtitle}>{t("payout.savedBody")}</Text>}
    </Card>
  );
}

import { newUuid, type Supply } from "@gnango/api-client";
import { Ionicons } from "@expo/vector-icons";
import * as Haptics from "expo-haptics";
import { router, Stack, useLocalSearchParams } from "expo-router";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Alert, Modal, Pressable, ScrollView, Text, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { ScanFrame, Scanner } from "@/components/scanner";
import { Badge, Button, Card, ErrorView, Loading, styles } from "@/components/ui";
import { lookupProduct, useProviderNames, useReceiveSupply, useSupply } from "@/lib/queries";
import { applyScan, type Counts, everything, receptionBody, setCount, variantForCode } from "@/lib/reception";
import { colors, radius, spacing } from "@/theme";

import { STATUS_TONE } from "../(tabs)/supplies";

export default function SupplyScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const supply = useSupply(id);
  if (supply.isLoading) return <Loading />;
  if (!supply.data) return <ErrorView error={supply.error} onRetry={() => void supply.refetch()} />;
  // remount when the supply changes (after a reception) so counts restart from what is still expected
  return <Reception key={supply.data.version} supply={supply.data} />;
}

function Reception({ supply }: { supply: Supply }) {
  const { t } = useTranslation();
  const providers = useProviderNames();
  const receive = useReceiveSupply(supply);
  const [key] = useState(newUuid);
  const [counts, setCounts] = useState<Counts>({});
  const [scanning, setScanning] = useState(false);
  const open = supply.lines.filter((l) => l.remaining > 0);
  const body = receptionBody(supply, counts);
  const receivable = ["draft", "ordered", "partially_received"].includes(supply.status);

  const submit = () =>
    receive.mutate(
      { key, lines: body.lines },
      {
        onSuccess: () => {
          void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
          Alert.alert(t("supplies.done"));
          router.back();
        },
      },
    );

  return (
    <View style={styles.screen}>
      <Stack.Screen
        options={{ title: supply.provider_id ? providers.get(supply.provider_id) ?? "" : t("supplies.noProvider") }}
      />
      <ScrollView contentContainerStyle={[styles.content, { paddingBottom: 140 }]}>
        <View style={styles.row}>
          <Badge tone={STATUS_TONE[supply.status]}>{t(`supplies.status.${supply.status}`)}</Badge>
          {supply.reference && <Text style={styles.subtitle}>{supply.reference}</Text>}
        </View>
        <ErrorView error={receive.error} />
        {receivable && open.length > 0 && (
          <View style={styles.row}>
            <Button
              style={{ flex: 1 }}
              title={t("supplies.scanItems")}
              icon={<Ionicons name="scan-outline" size={20} color={colors.surface} />}
              onPress={() => setScanning(true)}
            />
            <Button variant="secondary" title={t("supplies.receiveAll")} onPress={() => setCounts(everything(supply))} />
          </View>
        )}
        {supply.lines.map((l) => (
          <Card key={l.id}>
            <Text style={[styles.text, { fontWeight: "600" }]}>{l.label}</Text>
            <View style={styles.row}>
              <Text style={[styles.subtitle, { flex: 1 }]}>
                {l.quantity_received} / {l.quantity_ordered}
                {l.remaining > 0 ? ` · ${t("supplies.remaining", { count: l.remaining })}` : ""}
              </Text>
              {receivable && l.remaining > 0 && (
                <Stepper
                  label={l.label}
                  value={counts[l.id] ?? 0}
                  max={l.remaining}
                  onChange={(value) => setCounts((c) => setCount(supply, c, l.id, value))}
                />
              )}
            </View>
          </Card>
        ))}
      </ScrollView>
      {receivable && open.length > 0 && (
        <SafeAreaView edges={["bottom"]} style={{ position: "absolute", left: 0, right: 0, bottom: 0, padding: spacing.lg, backgroundColor: colors.surface, borderTopWidth: 1, borderColor: colors.line }}>
          <Button
            title={t("supplies.validate", { count: body.total })}
            disabled={body.total === 0}
            loading={receive.isPending}
            onPress={submit}
          />
        </SafeAreaView>
      )}
      <Modal visible={scanning} animationType="slide" onRequestClose={() => setScanning(false)}>
        <ScanToCount supply={supply} counts={counts} onCounts={setCounts} onClose={() => setScanning(false)} />
      </Modal>
    </View>
  );
}

function Stepper({ label, value, max, onChange }: { label: string; value: number; max: number; onChange: (v: number) => void }) {
  const button = (name: "remove" | "add", delta: number, disabled: boolean) => (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${name === "add" ? "+" : "−"} ${label}`}
      disabled={disabled}
      onPress={() => onChange(value + delta)}
      style={{ width: 44, height: 44, borderRadius: radius.md, alignItems: "center", justifyContent: "center", backgroundColor: colors.brandSoft, opacity: disabled ? 0.4 : 1 }}
    >
      <Ionicons name={name} size={22} color={colors.brandDark} />
    </Pressable>
  );
  return (
    <View style={styles.row}>
      {button("remove", -1, value <= 0)}
      <TextInput
        accessibilityLabel={label}
        keyboardType="number-pad"
        value={String(value)}
        onChangeText={(text) => onChange(Number(text.replace(/\D/g, "") || 0))}
        style={[styles.input, { width: 56, textAlign: "center", minHeight: 44 }]}
        selectTextOnFocus
      />
      {button("add", 1, value >= max)}
    </View>
  );
}

/** Each scan adds one unit to the matching line; codes already looked up are not asked again. */
function ScanToCount({
  supply,
  counts,
  onCounts,
  onClose,
}: {
  supply: Supply;
  counts: Counts;
  onCounts: (c: Counts) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const variants = useRef(new Map<string, string | null>());
  const latest = useRef(counts);
  latest.current = counts;
  const [feedback, setFeedback] = useState<{ text: string; ok: boolean } | null>(null);

  const onScan = async (code: string) => {
    let variantId = variants.current.get(code);
    if (variantId === undefined) {
      const product = await lookupProduct(code).catch(() => null);
      variantId = (product && variantForCode(product, code)?.id) ?? null;
      variants.current.set(code, variantId);
    }
    if (!variantId) {
      void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Error);
      return setFeedback({ text: t("supplies.scanUnknown", { code }), ok: false });
    }
    const { counts: next, result } = applyScan(supply, latest.current, variantId);
    latest.current = next;
    onCounts(next);
    if (result.kind === "added") {
      void Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium);
      setFeedback({ text: t("supplies.scanAdded", result), ok: true });
    } else {
      void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
      setFeedback({
        text: result.kind === "full" ? t("supplies.scanFull", { label: result.label }) : t("supplies.scanNotInSupply"),
        ok: false,
      });
    }
  };

  const total = receptionBody(supply, counts).total;
  return (
    <View style={{ flex: 1, backgroundColor: "#000" }}>
      <Scanner onScan={(code) => void onScan(code)} />
      <ScanFrame hint={t("scan.hint")} />
      <SafeAreaView edges={["bottom"]} style={{ position: "absolute", left: 0, right: 0, bottom: 0, padding: spacing.lg, gap: spacing.md }}>
        {feedback && (
          <View
            accessibilityLiveRegion="polite"
            style={{ backgroundColor: feedback.ok ? colors.brandSoft : colors.warningSoft, borderRadius: radius.md, padding: spacing.md }}
          >
            <Text style={{ color: feedback.ok ? colors.brandDark : colors.warning, fontWeight: "600" }}>{feedback.text}</Text>
          </View>
        )}
        <Button title={`${t("supplies.close")} (${total})`} onPress={onClose} />
      </SafeAreaView>
    </View>
  );
}

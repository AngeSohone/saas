import * as Haptics from "expo-haptics";
import { router, useFocusEffect } from "expo-router";
import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import { Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { ScanFrame, Scanner } from "@/components/scanner";
import { Button, Loading } from "@/components/ui";
import { errorMessage } from "@/lib/errors";
import { lookupProduct } from "@/lib/queries";
import { variantForCode } from "@/lib/reception";
import { colors, radius, spacing } from "@/theme";

/** Scan a barcode or QR code → the product (stock, price, provenance). */
export default function Scan() {
  const { t } = useTranslation();
  const [focused, setFocused] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  // the camera runs only while this tab is visible
  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      return () => setFocused(false);
    }, []),
  );

  const onScan = async (code: string) => {
    setBusy(true);
    try {
      const product = await lookupProduct(code);
      if (!product) {
        void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
        setMessage(t("scan.notFound", { code }));
        return;
      }
      void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      setMessage(null);
      const variant = variantForCode(product, code);
      router.push({ pathname: "/products/[id]", params: { id: product.id, ...(variant ? { variant: variant.id } : {}) } });
    } catch (error) {
      setMessage(errorMessage(error, t));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: "#000" }}>
      {focused && <Scanner paused={busy || !!message} onScan={(code) => void onScan(code)} />}
      <ScanFrame hint={t("scan.hint")} />
      {busy && <Loading />}
      {message && (
        <SafeAreaView edges={["bottom"]} style={{ position: "absolute", left: 0, right: 0, bottom: 0, padding: spacing.lg }}>
          <View style={{ backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.md }}>
            <Text style={{ color: colors.ink }}>{message}</Text>
            <Button title={t("scan.again")} onPress={() => setMessage(null)} />
          </View>
        </SafeAreaView>
      )}
    </View>
  );
}

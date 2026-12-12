import { type BarcodeType, CameraView, useCameraPermissions } from "expo-camera";
import { useRef } from "react";
import { useTranslation } from "react-i18next";
import { StyleSheet, Text, View } from "react-native";

import { Button, Loading } from "@/components/ui";
import { colors, spacing } from "@/theme";

/** Retail codes (EAN/UPC), Code 128 used by many suppliers, and QR codes. */
const TYPES: BarcodeType[] = ["qr", "ean13", "ean8", "upc_a", "upc_e", "code128", "code39", "itf14", "datamatrix"];

/**
 * Back camera that reports each code once: the same code is ignored for 1.5 s, so holding the phone
 * over one item does not count it ten times.
 */
export function Scanner({ onScan, paused }: { onScan: (code: string) => void; paused?: boolean }) {
  const { t } = useTranslation();
  const [permission, request] = useCameraPermissions();
  const last = useRef<{ code: string; at: number } | null>(null);

  if (!permission) return <Loading />;
  if (!permission.granted) {
    return (
      <View style={[StyleSheet.absoluteFill, { alignItems: "center", justifyContent: "center", padding: spacing.xl, gap: spacing.lg }]}>
        <Text style={{ textAlign: "center", color: colors.ink }}>{t("scan.permission")}</Text>
        <Button title={t("scan.allow")} onPress={() => void request()} />
      </View>
    );
  }
  return (
    <CameraView
      style={StyleSheet.absoluteFill}
      facing="back"
      barcodeScannerSettings={{ barcodeTypes: TYPES }}
      onBarcodeScanned={
        paused
          ? undefined
          : ({ data }) => {
              const now = Date.now();
              if (last.current?.code === data && now - last.current.at < 1500) return;
              last.current = { code: data, at: now };
              onScan(data);
            }
      }
    />
  );
}

export function ScanFrame({ hint }: { hint: string }) {
  return (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, { alignItems: "center", justifyContent: "center" }]}>
      <View style={{ width: 260, height: 180, borderWidth: 3, borderColor: colors.surface, borderRadius: 16 }} />
      <Text style={{ marginTop: spacing.lg, color: colors.surface, fontWeight: "600", textShadowColor: "#000", textShadowRadius: 4 }}>
        {hint}
      </Text>
    </View>
  );
}

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  type TextInputProps,
  View,
  type ViewStyle,
} from "react-native";

import Ionicons from "@expo/vector-icons/Ionicons";

import { Orbit } from "@/components/loader";
import { friendlyError } from "@/lib/errors";
import { colors, font, radius, spacing } from "@/theme";

type Variant = "primary" | "secondary" | "ghost";

export function Button({
  title,
  onPress,
  variant = "primary",
  loading,
  disabled,
  icon,
  style,
}: {
  title: string;
  onPress: () => void;
  variant?: Variant;
  loading?: boolean;
  disabled?: boolean;
  icon?: ReactNode;
  style?: ViewStyle;
}) {
  const inactive = disabled || loading;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: !!inactive, busy: !!loading }}
      disabled={inactive}
      onPress={onPress}
      style={({ pressed }) => [styles.button, styles[variant], pressed && { opacity: 0.8 }, inactive && { opacity: 0.5 }, style]}
    >
      {loading ? (
        <ActivityIndicator color={variant === "primary" ? colors.surface : colors.brand} />
      ) : (
        <>
          {icon}
          <Text style={[styles.buttonText, variant === "primary" ? { color: colors.surface } : { color: colors.brandDark }]}>
            {title}
          </Text>
        </>
      )}
    </Pressable>
  );
}

export function Field({ label, ...props }: TextInputProps & { label?: string }) {
  return (
    <View style={{ gap: spacing.xs }}>
      {label && <Text style={styles.label}>{label}</Text>}
      <TextInput placeholderTextColor={colors.muted} style={styles.input} accessibilityLabel={label} {...props} />
    </View>
  );
}

export function Card({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  return <View style={[styles.card, style]}>{children}</View>;
}

const TONES = {
  neutral: [colors.canvas, colors.muted],
  brand: [colors.brandSoft, colors.brandDark],
  warning: [colors.warningSoft, colors.warning],
  danger: [colors.dangerSoft, colors.danger],
} as const;

export function Badge({ tone = "neutral", children }: { tone?: keyof typeof TONES; children: ReactNode }) {
  const [bg, fg] = TONES[tone];
  return (
    <View style={[styles.badge, { backgroundColor: bg }]}>
      <Text style={{ color: fg, fontSize: 12, fontWeight: "600" }}>{children}</Text>
    </View>
  );
}

/** Loader inside a screen (the full-screen one is PageLoader). */
export function Loading() {
  const { t } = useTranslation();
  return (
    <View style={styles.center} accessibilityRole="progressbar" accessibilityLabel={t("common.loading")}>
      <Orbit size={32} />
    </View>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return (
    <View style={styles.center}>
      <Text style={{ color: colors.muted, textAlign: "center" }}>{children}</Text>
    </View>
  );
}

/** Calm alert: icon, short title, one helpful sentence, optional retry. */
export function ErrorView({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useTranslation();
  if (!error) return null;
  const { kind, title, message } = friendlyError(error, t);
  const soft = kind === "network" || kind === "conflict";
  const tone = soft ? { bg: colors.warningSoft, fg: colors.warning } : { bg: colors.dangerSoft, fg: colors.danger };
  const icon = kind === "network" ? "cloud-offline-outline" : kind === "forbidden" ? "lock-closed-outline" : "alert-circle-outline";
  return (
    <View style={[styles.error, { backgroundColor: tone.bg, alignItems: "flex-start" }]} accessibilityRole="alert">
      <Ionicons name={icon} size={22} color={tone.fg} style={{ marginTop: 1 }} />
      <View style={{ flex: 1 }}>
        <Text style={{ color: tone.fg, fontWeight: "700" }}>{title}</Text>
        <Text style={{ color: colors.ink, opacity: 0.8, marginTop: 2 }}>{message}</Text>
      </View>
      {onRetry && <Button variant="ghost" title={t("common.retry")} onPress={onRetry} />}
    </View>
  );
}

export const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.canvas },
  content: { padding: spacing.lg, gap: spacing.lg },
  center: { flex: 1, alignItems: "center", justifyContent: "center", padding: spacing.xl },
  title: { fontSize: font.title, fontFamily: "Poppins_600SemiBold", color: colors.ink },
  subtitle: { fontSize: font.small, color: colors.muted },
  text: { fontSize: font.body, color: colors.ink },
  label: { fontSize: font.small, fontWeight: "600", color: colors.ink },
  button: {
    minHeight: 48,
    borderRadius: radius.md,
    paddingHorizontal: spacing.lg,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: spacing.sm,
  },
  primary: { backgroundColor: colors.brand },
  secondary: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.line },
  ghost: { backgroundColor: "transparent" },
  buttonText: { fontSize: font.body, fontWeight: "600" },
  input: {
    minHeight: 48,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.surface,
    paddingHorizontal: spacing.md,
    fontSize: font.body,
    color: colors.ink,
  },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: spacing.lg, gap: spacing.sm, borderWidth: 1, borderColor: colors.line },
  badge: { borderRadius: 999, paddingHorizontal: spacing.sm, paddingVertical: 2, alignSelf: "flex-start" },
  error: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    backgroundColor: colors.dangerSoft,
    borderRadius: radius.md,
    padding: spacing.md,
  },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
  separator: { height: StyleSheet.hairlineWidth, backgroundColor: colors.line },
});

import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { AccessibilityInfo, Animated, Easing, Image, View } from "react-native";

import { colors, spacing } from "@/theme";

export const DISPLAY_FONT = "Poppins_700Bold";

/** The Gnango logo from gnango.com (packages/ui-tokens/src/brand), `height` in points. */
export function Logo({ height = 48 }: { height?: number }) {
  return (
    <Image
      source={require("../../assets/logo.png")}
      accessibilityLabel="Gnango"
      style={{ height, width: (height * 128) / 55 }}
      resizeMode="contain"
    />
  );
}

function useLoop(duration: number, easing = Easing.linear) {
  const value = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    let animation: Animated.CompositeAnimation | null = null;
    void AccessibilityInfo.isReduceMotionEnabled().then((reduce) => {
      animation = Animated.loop(Animated.timing(value, { toValue: 1, duration: reduce ? duration * 3 : duration, easing, useNativeDriver: true }));
      animation.start();
    });
    return () => animation?.stop();
  }, [value, duration, easing]);
  return value;
}

/** Orbit in brand green with an ochre head; `size` is the outer diameter. */
export function Orbit({ size = 28 }: { size?: number }) {
  const turn = useLoop(900, Easing.bezier(0.6, 0.2, 0.4, 0.8));
  const rotate = turn.interpolate({ inputRange: [0, 1], outputRange: ["0deg", "360deg"] });
  return (
    <Animated.View
      style={{
        width: size,
        height: size,
        borderRadius: size / 2,
        borderWidth: Math.max(3, size / 12),
        borderColor: colors.brandSoft,
        borderTopColor: colors.brand,
        borderRightColor: colors.accent,
        transform: [{ rotate }],
      }}
    />
  );
}

/** Full-screen loader: the Gnango logo breathing, the orbit and three bouncing dots. */
export function PageLoader() {
  const { t } = useTranslation();
  const breath = useLoop(1800, Easing.inOut(Easing.ease));
  const scale = breath.interpolate({ inputRange: [0, 0.5, 1], outputRange: [1, 0.92, 1] });
  return (
    <View
      accessibilityRole="progressbar"
      accessibilityLabel={t("common.loading")}
      style={{ flex: 1, alignItems: "center", justifyContent: "center", gap: spacing.lg, backgroundColor: colors.canvas }}
    >
      <Animated.View style={{ transform: [{ scale }] }}>
        <Logo height={56} />
      </Animated.View>
      <Orbit size={40} />
      <Dots />
    </View>
  );
}

function Dots() {
  const t = useLoop(1200);
  return (
    <View style={{ flexDirection: "row", gap: 6 }}>
      {[0, 1, 2].map((i) => {
        const start = i * 0.12;
        const opacity = t.interpolate({
          inputRange: [0, start, start + 0.2, start + 0.4, 1],
          outputRange: [0.25, 0.25, 1, 0.25, 0.25],
        });
        return <Animated.View key={i} style={{ width: 6, height: 6, borderRadius: 3, backgroundColor: colors.accent, opacity }} />;
      })}
    </View>
  );
}

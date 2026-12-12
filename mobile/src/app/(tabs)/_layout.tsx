import { Ionicons } from "@expo/vector-icons";
import { Tabs } from "expo-router";
import { useTranslation } from "react-i18next";
import type { ColorValue } from "react-native";

import { BlockedScreen } from "@/components/blocked";
import { useShop } from "@/lib/shop";
import { colors } from "@/theme";

type IconName = keyof typeof Ionicons.glyphMap;
const icon = (name: IconName) =>
  function TabIcon({ color, size }: { color: ColorValue; size: number }) {
    return <Ionicons name={name} color={color as string} size={size} />;
  };

export default function TabsLayout() {
  const { t } = useTranslation();
  const shop = useShop();
  if (shop.plan?.blocked) return <BlockedScreen />;
  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: colors.brand,
        tabBarInactiveTintColor: colors.muted,
        headerTitleStyle: { color: colors.ink, fontFamily: "Poppins_600SemiBold" },
        sceneStyle: { backgroundColor: colors.canvas },
      }}
    >
      <Tabs.Screen name="index" options={{ title: t("tabs.products"), tabBarIcon: icon("pricetags-outline") }} />
      <Tabs.Screen name="scan" options={{ title: t("tabs.scan"), tabBarIcon: icon("scan-outline"), headerShown: false }} />
      <Tabs.Screen
        name="supplies"
        options={{
          title: t("tabs.supplies"),
          tabBarIcon: icon("cube-outline"),
          href: shop.can("inventory.supply.receive") ? undefined : null,
        }}
      />
      <Tabs.Screen name="more" options={{ title: t("tabs.more"), tabBarIcon: icon("ellipsis-horizontal") }} />
    </Tabs>
  );
}

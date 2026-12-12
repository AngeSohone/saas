import type { AdminShop } from "@gnango/api-client";
import { useTranslation } from "react-i18next";
import { View } from "react-native";

import { Badge, styles } from "@/components/ui";
import { spacing } from "@/theme";

const STATUS_TONE = { trial: "warning", active: "brand", expired: "danger", suspended: "danger" } as const;

export function ShopBadges({ shop }: { shop: AdminShop }) {
  const { t } = useTranslation();
  const sub = shop.subscription;
  if (!sub) return <Badge>{t("admin.noPlan")}</Badge>;
  return (
    <View style={[styles.row, { flexWrap: "wrap", gap: spacing.xs }]}>
      <Badge tone="brand">{t(`plan.plans.${sub.plan}`)}</Badge>
      <Badge tone={STATUS_TONE[sub.status]}>{t(`plan.status.${sub.status}`)}</Badge>
    </View>
  );
}


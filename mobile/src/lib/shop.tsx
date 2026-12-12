import { type Membership, unwrap } from "@gnango/api-client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as SecureStore from "expo-secure-store";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { api, setApiShop } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const SELECTED = "gnango.shopId";

export type Permission =
  | "catalog.read" | "catalog.write" | "catalog.cost.read" | "catalog.providers.read"
  | "inventory.stock.read" | "inventory.stock.adjust" | "inventory.supply.write" | "inventory.supply.receive"
  | "inventory.stock.count" | "inventory.stock.transfer" | "inventory.stock.reserve"
  | "account.shop.read" | "account.payouts.manage" | "account.billing.manage"
  | "marketing.campaigns.publish" | "marketing.channels.manage"
  | "sales.read" | "sales.sale.create" | "sales.orders.manage" | "sales.customers.read" | "sales.customers.write";

interface ShopState {
  loading: boolean;
  memberships: Membership[];
  current: Membership | null;
  can: (permission: Permission) => boolean;
  /** Plan feature (after admin overrides), e.g. "social.whatsapp". */
  has: (feature: string) => boolean;
  /** `blocked`: plan expired or shop suspended; the app then only shows the blocked screen. */
  plan: { name: string; status: string; blocked: boolean } | null;
  select: (shopId: string) => void;
  me: { email: string | null; name: string | null; isAdmin: boolean } | null;
  reload: () => void;
}

const ShopContext = createContext<ShopState | null>(null);

/** Selected shop and its permissions (from account-service /authz, like the gateway). */
export function ShopProvider({ children }: { children: ReactNode }) {
  const auth = useAuth();
  const queryClient = useQueryClient();
  const signedIn = auth.status === "signedIn";
  const me = useQuery({
    queryKey: ["me"],
    enabled: signedIn,
    staleTime: 60_000,
    queryFn: () => unwrap(api.account.GET("/api/v1/me")),
  });
  const [selected, setSelected] = useState<string | null>(() => SecureStore.getItem(SELECTED));
  const memberships = useMemo(() => me.data?.shops ?? [], [me.data]);
  const current = memberships.find((m) => m.shop_id === selected) ?? memberships[0] ?? null;
  if (current) setApiShop({ id: current.shop_id, role: current.role });

  const authz = useQuery({
    queryKey: ["authz", current?.shop_id],
    enabled: signedIn && !!current,
    staleTime: 60_000,
    queryFn: () => unwrap(api.account.GET("/api/v1/authz", { params: { header: { "X-Shop-Id": current!.shop_id } } })),
  });

  useEffect(() => {
    if (!signedIn) queryClient.clear();
  }, [signedIn, queryClient]);

  const select = useCallback(
    (shopId: string) => {
      void SecureStore.setItemAsync(SELECTED, shopId);
      setSelected(shopId);
      queryClient.removeQueries({ predicate: (q) => !["me", "authz"].includes(String(q.queryKey[0])) });
    },
    [queryClient],
  );

  const permissions = useMemo(() => new Set(authz.data?.permissions ?? []), [authz.data]);
  const features = useMemo(() => new Set(authz.data?.features ?? []), [authz.data]);
  const value = useMemo<ShopState>(
    () => ({
      loading: me.isLoading || (!!current && authz.isLoading),
      memberships,
      current,
      can: (p) => permissions.has(p),
      has: (f) => features.has(f),
      plan: authz.data
        ? { name: authz.data.plan ?? "starter", status: authz.data.status ?? "trial", blocked: !!authz.data.blocked }
        : null,
      select,
      me: me.data ? { email: me.data.email ?? null, name: me.data.name ?? null, isAdmin: me.data.is_admin } : null,
      reload: () => void me.refetch(),
    }),
    [me, current, authz.isLoading, authz.data, memberships, permissions, features, select],
  );
  return <ShopContext.Provider value={value}>{children}</ShopContext.Provider>;
}

export function useShop(): ShopState {
  const ctx = useContext(ShopContext);
  if (!ctx) throw new Error("useShop outside ShopProvider");
  return ctx;
}

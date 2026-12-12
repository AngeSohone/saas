import { type Membership, unwrap } from "@gnango/api-client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { api, setApiShop } from "@/api";
import { useAuth } from "@/auth/auth";

const SELECTED = "gnango.shopId";

export type Permission =
  | "account.shop.read" | "account.shop.write" | "account.members.manage" | "account.payouts.manage"
  | "account.billing.manage" | "marketing.campaigns.publish" | "marketing.channels.manage"
  | "catalog.read" | "catalog.write" | "catalog.cost.read" | "catalog.providers.read" | "catalog.providers.write"
  | "inventory.stock.read" | "inventory.stock.adjust" | "inventory.supply.write" | "inventory.supply.receive"
  | "inventory.stock.count" | "inventory.stock.transfer" | "inventory.stock.reserve"
  | "inventory.locations.manage"
  | "sales.read" | "sales.sale.create" | "sales.orders.manage" | "sales.customers.read" | "sales.customers.write";

interface ShopState {
  loading: boolean;
  memberships: Membership[];
  current: Membership | null;
  permissions: ReadonlySet<string>;
  can: (permission: Permission) => boolean;
  /** Feature of the shop's plan (after admin overrides), e.g. "social.facebook". */
  has: (feature: string) => boolean;
  plan: { name: string; status: string; blocked: boolean } | null;
  select: (shopId: string) => void;
  me: { userId: string; email: string | null; name: string | null; isAdmin: boolean } | null;
}

const ShopContext = createContext<ShopState | null>(null);

export function useMe(enabled = true) {
  return useQuery({ queryKey: ["me"], enabled, queryFn: () => unwrap(api.account.GET("/api/v1/me")), staleTime: 60_000 });
}

/**
 * The selected shop. Its role and permissions come from account-service /authz (the same decision the
 * gateway uses), so the UI never re-implements the role rules; the services enforce them anyway.
 */
export function ShopProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const auth = useAuth();
  const me = useMe(auth.status === "signedIn");
  const memberships = useMemo(() => me.data?.shops ?? [], [me.data]);
  const [selected, setSelected] = useState<string | null>(() => localStorage.getItem(SELECTED));
  const current = memberships.find((m) => m.shop_id === selected) ?? memberships[0] ?? null;

  if (current) setApiShop({ id: current.shop_id, role: current.role });
  const authz = useQuery({
    queryKey: ["authz", current?.shop_id],
    enabled: !!current,
    staleTime: 60_000,
    queryFn: () => unwrap(api.account.GET("/api/v1/authz", { params: { header: { "X-Shop-Id": current!.shop_id } } })),
  });

  useEffect(() => {
    if (!current) return setApiShop(null);
    setApiShop({ id: current.shop_id, role: (authz.data?.role ?? current.role) as "owner" | "vendor" | "admin" });
  }, [current, authz.data]);

  const select = useCallback(
    (shopId: string) => {
      localStorage.setItem(SELECTED, shopId);
      setSelected(shopId);
      const next = memberships.find((m) => m.shop_id === shopId);
      if (next) setApiShop({ id: next.shop_id, role: next.role });
      queryClient.removeQueries({ predicate: (q) => !["me", "authz"].includes(String(q.queryKey[0])) });
    },
    [memberships, queryClient],
  );

  const permissions = useMemo(() => new Set(authz.data?.permissions ?? []), [authz.data]);
  const features = useMemo(() => new Set(authz.data?.features ?? []), [authz.data]);
  const value = useMemo<ShopState>(
    () => ({
      loading: me.isLoading || (!!current && authz.isLoading),
      memberships,
      current,
      permissions,
      can: (p) => permissions.has(p),
      has: (f) => features.has(f),
      plan: authz.data
        ? { name: authz.data.plan ?? "starter", status: authz.data.status ?? "trial", blocked: !!authz.data.blocked }
        : null,
      select,
      me: me.data
        ? { userId: me.data.user_id, email: me.data.email ?? null, name: me.data.name ?? null, isAdmin: me.data.is_admin }
        : null,
    }),
    [me.isLoading, me.data, current, authz.isLoading, authz.data, memberships, permissions, features, select],
  );
  return <ShopContext.Provider value={value}>{children}</ShopContext.Provider>;
}

export function useShop(): ShopState {
  const ctx = useContext(ShopContext);
  if (!ctx) throw new Error("useShop outside ShopProvider");
  return ctx;
}

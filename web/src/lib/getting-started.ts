import { useCallback, useState } from "react";

import type { Permission } from "@/shop";

export interface TourStep {
  id: string;
  /** Needed to do it; without it the step is shown as "reserved for the owner". */
  permission: Permission;
  to: string;
  /** Number of "how to" lines under `tour.steps.<id>.how1…`. */
  how: number;
  /** Detected from the shop's data (a first product exists, an account is linked…) instead of ticked by hand. */
  auto?: "product" | "social" | "team";
}

/** In the order a new shop follows. Sellers see the same list: what they cannot do is marked as the owner's. */
export const STEPS: TourStep[] = [
  {
    id: "product",
    permission: "catalog.write",
    to: "/products/new",
    how: 4,
    auto: "product",
  },
  { id: "import", permission: "catalog.write", to: "/products/import", how: 4 },
  {
    id: "stock",
    permission: "inventory.supply.write",
    to: "/supplies/new",
    how: 3,
  },
  {
    id: "social",
    permission: "marketing.channels.manage",
    to: "/settings",
    how: 3,
    auto: "social",
  },
  {
    id: "publish",
    permission: "marketing.campaigns.publish",
    to: "/products",
    how: 4,
  },
  { id: "payments", permission: "account.shop.write", to: "/settings", how: 3 },
  { id: "sale", permission: "sales.sale.create", to: "/sales", how: 3 },
  {
    id: "customers",
    permission: "sales.customers.read",
    to: "/customers",
    how: 2,
  },
  {
    id: "team",
    permission: "account.members.manage",
    to: "/team",
    how: 3,
    auto: "team",
  },
];

interface Saved {
  done: string[];
  dismissed: boolean;
}

const key = (shopId: string, userId: string) =>
  `gnango.tour.${shopId}.${userId}`;

function read(storageKey: string): Saved {
  try {
    const raw = JSON.parse(
      localStorage.getItem(storageKey) ?? "null",
    ) as Saved | null;
    return { done: raw?.done ?? [], dismissed: !!raw?.dismissed };
  } catch {
    return { done: [], dismissed: false };
  }
}

/** What this person has ticked, per shop and per person (kept in the browser). */
export function useTourProgress(shopId: string, userId: string) {
  const storageKey = key(shopId, userId);
  const [state, setState] = useState(() => read(storageKey));
  const save = useCallback(
    (next: Saved) => {
      setState(next);
      localStorage.setItem(storageKey, JSON.stringify(next));
    },
    [storageKey],
  );
  return {
    done: new Set(state.done),
    dismissed: state.dismissed,
    toggle: (id: string) =>
      save({
        ...state,
        done: state.done.includes(id)
          ? state.done.filter((d) => d !== id)
          : [...state.done, id],
      }),
    dismiss: (dismissed: boolean) => save({ ...state, dismissed }),
  };
}

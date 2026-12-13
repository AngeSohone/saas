import { useSyncExternalStore } from "react";

import type { Permission } from "@/shop";

export interface Scene {
  id: string;
  /** The real screen the scene plays on. */
  to: string;
  /** `data-tour` value of the element to light up; none: the whole screen. */
  target: string;
  /** Scenes the person cannot act on are skipped. */
  permission?: Permission;
  seconds: number;
}

/** The seller's walkthrough, in the order of a day's work: look, sell, get paid, follow up. */
export const SCENES: Scene[] = [
  { id: "welcome", to: "/", target: "nav", seconds: 15 },
  { id: "products", to: "/products", target: "page", seconds: 15 },
  {
    id: "newSale",
    to: "/sales",
    target: "sales-new",
    permission: "sales.sale.create",
    seconds: 15,
  },
  {
    id: "payment",
    to: "/sales",
    target: "sales-new",
    permission: "sales.sale.create",
    seconds: 15,
  },
  {
    id: "stock",
    to: "/sales",
    target: "page",
    permission: "sales.sale.create",
    seconds: 15,
  },
  {
    id: "orders",
    to: "/orders",
    target: "page",
    permission: "sales.read",
    seconds: 15,
  },
  {
    id: "customers",
    to: "/customers",
    target: "page",
    permission: "sales.customers.read",
    seconds: 15,
  },
  // the bell is the owner's: the seller's tour ends on the dashboard instead
  {
    id: "bell",
    to: "/",
    target: "bell",
    permission: "account.members.manage",
    seconds: 15,
  },
  { id: "end", to: "/", target: "page", seconds: 15 },
];

interface State {
  open: boolean;
  index: number;
  playing: boolean;
  /** `data-tour` of the lit-up element: the phone menu opens itself when it is the nav. */
  target: string | null;
}

let state: State = { open: false, index: 0, playing: false, target: null };
const listeners = new Set<() => void>();

function set(next: Partial<State>) {
  state = { ...state, ...next };
  listeners.forEach((l) => l());
}

const reducedMotion = () =>
  typeof matchMedia === "function" &&
  matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Plays by itself, unless the person asked their system for less motion. */
export const walkthrough = {
  start: () => set({ open: true, index: 0, playing: !reducedMotion() }),
  close: () => set({ open: false, playing: false, target: null }),
  focus: (target: string | null) => set({ target }),
  go: (index: number) => set({ index, playing: state.playing }),
  play: (playing: boolean) => set({ playing }),
};

export function useWalkthrough(): State {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => state,
  );
}

import { useCallback, useEffect, useState } from "react";

/** One line of the customer's cart: an article (variant) and how many. Prices are read from the catalogue. */
export interface CartLine {
  variant_id: string;
  quantity: number;
}

const key = (shopId: string) => `gnango.cart.${shopId}`;
const EVENT = "gnango:cart";

export function readCart(shopId: string): CartLine[] {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(key(shopId)) ?? "[]");
    if (!Array.isArray(raw)) return [];
    return raw.filter(
      (l): l is CartLine =>
        typeof l?.variant_id === "string" &&
        Number.isInteger(l?.quantity) &&
        l.quantity > 0,
    );
  } catch {
    return [];
  }
}

function writeCart(shopId: string, lines: CartLine[]) {
  localStorage.setItem(key(shopId), JSON.stringify(lines));
  window.dispatchEvent(new Event(EVENT));
}

/** Adds units of a variant, never above `max` units in the whole cart. Returns false when the cart is full. */
export function addToCart(
  lines: CartLine[],
  variantId: string,
  max: number,
  quantity = 1,
): CartLine[] | null {
  const total = lines.reduce((n, l) => n + l.quantity, 0);
  if (total + quantity > max) return null;
  const found = lines.find((l) => l.variant_id === variantId);
  return found
    ? lines.map((l) =>
        l === found ? { ...l, quantity: l.quantity + quantity } : l,
      )
    : [...lines, { variant_id: variantId, quantity }];
}

/** The cart of a shop, kept in the browser and shared between tabs and pages. */
export function useCart(shopId: string) {
  const [lines, setLines] = useState(() => readCart(shopId));
  useEffect(() => {
    const sync = () => setLines(readCart(shopId));
    sync();
    window.addEventListener(EVENT, sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener(EVENT, sync);
      window.removeEventListener("storage", sync);
    };
  }, [shopId]);
  const set = useCallback(
    (next: CartLine[]) => writeCart(shopId, next),
    [shopId],
  );
  return {
    lines,
    count: lines.reduce((n, l) => n + l.quantity, 0),
    set,
    clear: () => set([]),
  };
}

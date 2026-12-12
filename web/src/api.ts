import { createApi, type ShopContext } from "@gnango/api-client";

import { getAccessToken, userManager } from "@/auth/auth";
import { config } from "@/config";
import i18n from "@/i18n";

let shop: ShopContext | null = null;

/** Called by ShopProvider when the selected shop (or the user's verified role in it) changes. */
export function setApiShop(next: ShopContext | null): void {
  shop = next;
}

export const api = createApi({
  baseUrl: config.apiBaseUrl,
  getAccessToken,
  getShop: () => shop,
  sendGatewayHeaders: config.sendGatewayHeaders,
  language: () => i18n.language || "fr",
  onUnauthorized: () => void userManager.removeUser(),
});

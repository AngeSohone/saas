import { createApi, type ShopContext } from "@gnango/api-client";

import { config } from "@/config";
import i18n from "@/i18n";
import { getAccessToken, refresh } from "@/lib/auth";

let shop: ShopContext | null = null;
export function setApiShop(next: ShopContext | null) {
  shop = next;
}

export const api = createApi({
  baseUrl: config.apiUrl,
  getAccessToken,
  getShop: () => shop,
  sendGatewayHeaders: config.sendGatewayHeaders,
  language: () => i18n.language,
  onUnauthorized: () => void refresh(),
});

import { describe, expect, it } from "vitest";

import { shopSlugFromHost } from "./shop-host";

describe("shopSlugFromHost", () => {
  it("reads the shop's subdomain", () => {
    expect(shopSlugFromHost("awa.gnango.com", "gnango.com")).toBe("awa");
    expect(shopSlugFromHost("Boutique-Awa.Gnango.com", "gnango.com")).toBe(
      "boutique-awa",
    );
    expect(shopSlugFromHost("awa.localhost", "localhost")).toBe("awa");
  });
  it("is not a shop on the app's own hosts, other domains or nested names", () => {
    for (const host of [
      "gnango.com",
      "app.gnango.com",
      "api.gnango.com",
      "auth.gnango.com",
      "www.gnango.com",
      "awa.evil.com",
      "x.awa.gnango.com",
      "localhost",
    ])
      expect(shopSlugFromHost(host, "gnango.com")).toBeNull();
  });
  it("is off when no shop domain is configured", () => {
    expect(shopSlugFromHost("awa.gnango.com", "")).toBeNull();
  });
});

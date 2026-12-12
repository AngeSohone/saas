import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vitest/config";

// Only the pure logic (src/lib, src/i18n) is unit-tested here; screens need a device or simulator.
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: { include: ["src/**/*.test.ts"], environment: "node" },
});

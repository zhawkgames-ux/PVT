import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// Unit tests for pure TypeScript logic (formatting, storage, navigation config).
export default defineConfig({
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts"],
  },
});

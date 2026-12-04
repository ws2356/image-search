/**
 * Purpose: Run pure decision tests without starting an unused hot-reload socket.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { defineConfig } from "vitest/config";
import { createServer } from "node:http";

export default defineConfig({
  plugins: [{
    name: "snapget-test-server",
    enforce: "post",
    configResolved(config) {
      config.server.hmr = { server: createServer() };
    },
  }],
  test: { include: ["tests/**/*.test.ts"] },
});

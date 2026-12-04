/**
 * Purpose: Run pure decision tests without starting an unused hot-reload socket.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { defineConfig } from "vitest/config";

export default defineConfig({
  server: { hmr: false },
  test: { include: ["tests/**/*.test.ts"] },
});

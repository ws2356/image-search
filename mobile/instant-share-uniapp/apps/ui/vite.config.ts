/**
 * Purpose: Produce offline HTML resources that work below the App's local asset path.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

export default defineConfig({
  base: "./",
  plugins: [vue()],
  build: { outDir: "../../dist/ui", emptyOutDir: true, target: "es2020" },
});

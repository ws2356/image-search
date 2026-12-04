/**
 * Purpose: Initialize the uni-app host for the offline interface.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { createSSRApp } from "vue";
import App from "./App.vue";

export function createApp() {
  return { app: createSSRApp(App) };
}

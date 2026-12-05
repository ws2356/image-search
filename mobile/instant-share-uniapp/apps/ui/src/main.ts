/**
 * Purpose: Mount the offline interface with the shared Vant theme.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { createApp } from "vue";
import App from "./App.vue";
import "vant/lib/index.css";
import "@snapget/theme";
import "./style.css";

createApp(App).mount("#app");

/**
 * Purpose: Mount the offline interface with the shared Vant theme.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { createApp } from "vue";
import { Locale } from "vant";
import enUS from "vant/es/locale/lang/en-US";
import App from "./App.vue";
import "vant/lib/index.css";
import "@snapget/theme";
import "./style.css";

Locale.use("en-US", enUS);
createApp(App).mount("#app");

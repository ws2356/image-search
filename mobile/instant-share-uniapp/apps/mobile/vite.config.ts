/**
 * Purpose: Compile the App shell separately from the standard DOM interface.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { defineConfig } from "vite";
import uni from "@dcloudio/vite-plugin-uni";

export default defineConfig({ plugins: [uni()] });

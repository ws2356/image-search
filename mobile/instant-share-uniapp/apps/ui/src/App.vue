<!--
Purpose: Provide a minimal real-device entry point before feature and visual expansion.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import type { NativeStatus } from "@snapget/core";
import { NativeBridge } from "./native";

const bridge = new NativeBridge();
const status = ref<NativeStatus>({ available: false, platform: "web", message: "浏览器仅供界面开发，请在 App 内验证原生功能。" });
const error = ref("");

async function checkNative() {
  error.value = "";
  try {
    status.value = await bridge.request<NativeStatus>("status");
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : String(reason);
  }
}

onMounted(() => {
  document.addEventListener("UniAppJSBridgeReady", checkNative);
  if (window.uni) void checkNative();
});
onUnmounted(() => {
  document.removeEventListener("UniAppJSBridgeReady", checkNative);
  bridge.dispose();
});
</script>

<template>
  <main>
    <h1>SnapGet</h1>
    <p>与电脑在局域网内直接分享文本、链接和图片。</p>
    <section aria-label="运行环境">
      <h2>运行环境</h2>
      <p role="status">{{ status.message }}</p>
      <button type="button" @click="checkNative">检查原生能力</button>
      <p v-if="error" role="alert">{{ error }}</p>
    </section>
  </main>
</template>

<!--
Purpose: Provide a minimal real-device entry point before feature and visual expansion.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { parseShareLink, type NativeStatus, type ShareLink } from "@snapget/core";
import { NativeBridge } from "./native";

const bridge = new NativeBridge();
const status = ref<NativeStatus>({ available: false, platform: "web", message: "浏览器仅供界面开发，请在 App 内验证原生功能。" });
const statusError = ref("");
const scanError = ref("");
const scannedLink = ref<ShareLink>();
const scanning = ref(false);

async function checkNative() {
  statusError.value = "";
  try {
    status.value = await bridge.request<NativeStatus>("status");
  } catch (reason) {
    statusError.value = reason instanceof Error ? reason.message : String(reason);
  }
}

async function scanShareLink() {
  scanError.value = "";
  scannedLink.value = undefined;
  scanning.value = true;
  try {
    const result = await bridge.request<{ text: string }>("scanShareLink", {}, 300_000);
    scannedLink.value = parseShareLink(result.text);
  } catch (reason) {
    scanError.value = reason instanceof Error ? reason.message : String(reason);
  } finally {
    scanning.value = false;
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
      <p v-if="statusError" role="alert">{{ statusError }}</p>
    </section>
    <section aria-label="接收分享">
      <h2>接收电脑分享</h2>
      <p>扫描电脑上的 SnapGet 二维码。</p>
      <button type="button" :disabled="scanning" @click="scanShareLink">
        {{ scanning ? "正在等待扫描结果…" : "扫描二维码" }}
      </button>
      <div v-if="scannedLink" role="status">
        <h3>分享链接已识别</h3>
        <p>地址：{{ scannedLink.hosts.join("、") }}</p>
        <p>HTTP 端口：{{ scannedLink.httpPort }}</p>
        <p>TLS 端口：{{ scannedLink.tlsPort }}</p>
      </div>
      <p v-if="scanError" role="alert">{{ scanError }}</p>
    </section>
  </main>
</template>

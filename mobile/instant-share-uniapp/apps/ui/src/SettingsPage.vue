<!--
Purpose: Keep trusted computer management on a dedicated settings page.
Author: GPT-6 (Codex)
Created: 2026-12-06
-->
<script setup lang="ts">
import { Button as VanButton, Icon as VanIcon, Tag as VanTag } from "vant";
import type { Peer } from "@snapget/core";

defineProps<{ peers: Peer[]; busy: boolean }>();
defineEmits<{ back: []; forget: [deviceId: string] }>();
</script>

<template>
  <section aria-label="设置">
    <header class="settings-heading">
      <VanButton plain icon="arrow-left" @click="$emit('back')">返回首页</VanButton>
      <h1>设置</h1>
    </header>
    <section class="card" aria-label="信任设备">
      <div class="search-heading"><h2>已信任的电脑</h2><VanTag plain>{{ peers.length }} 台</VanTag></div>
      <p v-if="!peers.length" class="muted">首次发送时输入电脑显示的 PIN，之后可免输 PIN 分享。</p>
      <article v-for="peer in peers" :key="peer.deviceId" class="peer">
        <div class="item-heading"><span class="file-icon" aria-hidden="true"><VanIcon name="desktop-o" /></span><div class="item-title"><h3>{{ peer.name }}</h3><p class="mono muted">{{ peer.deviceId }}</p></div></div>
        <VanButton size="small" plain type="danger" :disabled="busy" @click="$emit('forget', peer.deviceId)">删除本地信任</VanButton>
      </article>
      <p v-if="peers.length" class="muted footnote">删除后，下次向这台电脑发送时需要重新验证 PIN。</p>
    </section>
  </section>
</template>

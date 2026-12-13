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
  <section aria-label="Settings">
    <header class="settings-heading">
      <VanButton class="settings-back-button" icon="arrow-left" @click="$emit('back')">Back</VanButton>
      <h1>Settings</h1>
    </header>
    <section class="card" aria-label="Trusted Computers">
      <div class="search-heading"><h2>Trusted Computers</h2><VanTag plain>{{ peers.length }}</VanTag></div>
      <p v-if="!peers.length" class="muted">Enter the PIN shown on the computer the first time you send. Future shares to that computer skip the PIN.</p>
      <article v-for="peer in peers" :key="peer.deviceId" class="peer">
        <div class="item-heading"><span class="file-icon" aria-hidden="true"><VanIcon name="desktop-o" /></span><div class="item-title"><h3>{{ peer.name }}</h3><p class="mono muted">{{ peer.deviceId }}</p></div></div>
        <VanButton size="small" plain type="danger" :disabled="busy" @click="$emit('forget', peer.deviceId)">Forget Computer</VanButton>
      </article>
      <p v-if="peers.length" class="muted footnote">If you forget a computer, you’ll need its PIN the next time you send to it.</p>
    </section>
  </section>
</template>

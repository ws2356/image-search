<!-- Keep shortcut labels consistent beside the controls they describe.
Author: Codex (GPT-6)
Created: 2026-11-28
-->
<script setup lang="ts">
defineProps<{ keys: string }>()
</script>

<template>
  <kbd class="shortcut-hint">{{ keys }}</kbd>
</template>

<style scoped>
.shortcut-hint {
  display: inline-block;
  padding-block: var(--dts-space-xs);
  padding-inline: var(--dts-space-s);
  margin-inline: var(--dts-space-xs);
  border: var(--dts-border-width) solid var(--dts-color-border);
  border-radius: var(--dts-radius-s);
  background: var(--dts-color-bg-surface);
  color: var(--dts-color-text-secondary);
  font-family: inherit;
  font-size: var(--dts-font-size-xs);
  font-weight: normal;
  white-space: nowrap;
}
</style>

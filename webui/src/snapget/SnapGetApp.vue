<!-- Connect the native bridge to the presentation-only sharing view.
     Author: Codex (GPT-5); Created: 2026-11-30 -->
<script setup lang="ts">
import { useSnapGetState } from './bridge'
import SnapGetView from './SnapGetView.vue'

const { state, error, busy, perform } = useSnapGetState()
</script>

<template>
  <SnapGetView :state="state" :error="error" :busy="busy" @action="perform" />
</template>

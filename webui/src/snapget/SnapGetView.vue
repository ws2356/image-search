<!-- Render sharing states with AuSearch's Element Plus components and theme.
     Author: Codex (GPT-5); Created: 2026-11-30 -->
<script setup lang="ts">
import { computed } from 'vue'
import type { NativeAction, SnapGetState } from './bridge'
import HomeView from './HomeView.vue'

const props = defineProps<{ state: SnapGetState; error?: string; busy?: boolean }>()
const emit = defineEmits<{ action: [action: NativeAction] }>()
const terminal = computed(() => props.state.kind === 'receive'
  && ['success', 'failed', 'timed_out', 'aborted', 'busy'].includes(props.state.phase))
const success = computed(() => props.state.kind === 'receive' && props.state.phase === 'success')
const title = computed(() => {
  const state = props.state
  if (state.kind === 'idle' || state.kind === 'home') return 'SnapGet'
  if (state.kind === 'send') {
    return state.phase === 'claimed' ? 'Delivered' : state.phase === 'expired' ? 'Share expired' : 'Scan to receive'
  }
  if (state.phase === 'displaying_pin') return 'Verify your connection'
  if (success.value) return 'Received'
  if (terminal.value) return state.phase === 'aborted' ? 'Transfer canceled' : 'Transfer interrupted'
  return state.phase === 'delivering' ? 'Saving your share' : 'Receiving your share'
})
</script>

<template>
  <HomeView v-if="state.kind === 'home' || state.kind === 'idle'"
    :state="state.kind === 'home' ? state : { kind: 'home', ready: false, pc_name: '', selection: null }"
    :error="error" :busy="busy" @action="emit('action', $event)" />
  <main v-else class="share-window">
    <nav v-if="state.kind === 'send'" class="share-navigation" aria-label="Share navigation">
      <el-button text :disabled="busy" @click="emit('action', 'go_home')">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
          <path d="m12 5-7 7 7 7M5 12h14" />
        </svg>
        Back to Home
      </el-button>
      <span>SnapGet</span>
    </nav>
    <section class="share-body" aria-live="polite">
      <h1>{{ title }}</h1>
      <template v-if="state.kind === 'send'">
        <p v-if="state.phase === 'waiting'">Open your phone's camera and scan the code.</p>
        <p v-else-if="state.phase === 'claimed'">
          {{ state.peer_device_name ? `Delivered to ${state.peer_device_name}` : 'Your share has been delivered.' }}
        </p>
        <p v-else>Share again from your computer to generate a new code.</p>
        <img v-if="state.phase === 'waiting' && state.qr_image" class="qr-code"
          :src="state.qr_image" alt="Scan this QR code to receive the share" />
        <el-tag v-if="state.address && state.phase === 'waiting'" type="info">{{ state.address }}</el-tag>
        <el-card v-if="state.filenames.length" shadow="never" class="payload-card">
          <strong>{{ state.file_count }} {{ state.file_count === 1 ? 'file' : 'files' }}</strong>
          <ul class="file-list"><li v-for="(name, index) in state.filenames" :key="index">{{ name }}</li></ul>
        </el-card>
        <p v-if="state.pc_name">From {{ state.pc_name }}</p>
      </template>
      <template v-else>
        <p>{{ state.device_name ? `From ${state.device_name}` : 'From your phone' }}</p>
        <template v-if="state.phase === 'displaying_pin'">
          <p>Check that this PIN matches the one on your phone.</p>
          <div class="pin-code" aria-label="Verification PIN">{{ state.pin_code || '······' }}</div>
          <el-tag type="info">Waiting for confirmation on your phone</el-tag>
        </template>
        <template v-else-if="!terminal">
          <el-progress v-if="state.image_count > 1" type="circle"
            :percentage="Math.round(state.download_progress * 100)" />
          <div v-else class="activity-ring" role="status" aria-label="Transfer in progress"></div>
          <p>{{ state.message }}</p>
        </template>
        <el-alert v-else-if="!success" :title="state.error_message || state.message"
          :type="state.phase === 'aborted' ? 'info' : 'error'" :closable="false" show-icon />
        <template v-else>
          <el-tag type="success">Transfer complete</el-tag>
          <p>{{ state.message }}</p>
          <el-card v-if="state.text_content" shadow="never" class="payload-card">
            <pre>{{ state.text_content }}</pre>
            <el-button :disabled="busy" @click="emit('action', 'copy_text')">Copy text</el-button>
          </el-card>
          <el-card v-if="state.file_path" shadow="never" class="payload-card">
            <p class="file-path">{{ state.file_path }}</p>
            <el-button :disabled="busy" @click="emit('action', 'reveal_file')">Show in folder</el-button>
          </el-card>
        </template>
      </template>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
    </section>
    <footer>
      <el-button v-if="state.kind === 'send' && state.phase === 'waiting'
        || state.kind === 'receive' && !terminal"
        :disabled="busy" @click="emit('action', 'cancel')">Cancel</el-button>
      <el-button v-else :disabled="busy" @click="emit('action', 'dismiss')">Close</el-button>
    </footer>
  </main>
</template>

<style scoped>
.share-window {
  min-height: 100vh;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  padding: var(--dts-space-l);
  gap: var(--dts-space-l);
  background: var(--dts-color-bg-surface);
}
.share-body { display: flex; flex: 1; flex-direction: column; align-items: center; gap: var(--dts-space-m); text-align: center; min-width: 0; }
h1 { margin: var(--dts-space-s) 0 0; font-size: var(--dts-font-size-xl); }
p { margin: 0; color: var(--dts-color-text-secondary); line-height: 1.6; overflow-wrap: anywhere; }
.pin-code { font-size: var(--dts-share-pin-font-size); font-variant-numeric: tabular-nums; letter-spacing: var(--dts-share-pin-letter-spacing); padding: var(--dts-space-l) 0; }
.qr-code { width: min(100%, var(--dts-backup-qr-size)); aspect-ratio: 1; image-rendering: pixelated; }
.payload-card { width: 100%; box-sizing: border-box; text-align: left; }
pre, .file-list { white-space: pre-wrap; overflow-wrap: anywhere; max-height: var(--dts-share-preview-height); overflow: auto; font: inherit; }
.file-list { padding-left: var(--dts-space-m); }
.file-path { margin-bottom: var(--dts-space-m); }
footer { display: flex; justify-content: center; }
.share-navigation { display: flex; align-items: center; justify-content: space-between; gap: var(--dts-space-s); color: var(--dts-color-text-muted); font-size: var(--dts-font-size-s); }
.share-navigation .el-button { padding-left: 0; }
.share-navigation svg { width: var(--dts-font-size-l); height: var(--dts-font-size-l); margin-right: var(--dts-space-xs); }
.activity-ring { width: var(--dts-share-spinner-size); height: var(--dts-share-spinner-size); margin: var(--dts-space-l); border: var(--dts-share-spinner-border-width) solid var(--dts-color-border); border-top-color: var(--dts-color-primary); border-radius: 50%; animation: spin 1s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .activity-ring { animation: none; } }
</style>

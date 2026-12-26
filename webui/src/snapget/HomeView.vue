<!-- Let desktop users choose what to share before showing the outgoing QR code.
     Author: Codex (GPT-5); Created: 2026-12-23 -->
<script setup lang="ts">
import { ref, useTemplateRef } from 'vue'
import type { HomeState, NativeAction } from './bridge'
import installQr from './snapget-install-qr.svg'
import appIcon from './snapget.png'

defineProps<{ state: HomeState; error?: string; busy?: boolean }>()
const emit = defineEmits<{ action: [action: NativeAction] }>()
const sourcePickerOpen = ref(false)
const receiveCard = useTemplateRef<HTMLElement>('receiveCard')
const mobileInstallUrl = 'https://www.boldman.net/snapget-install.html'
const installCopyStatus = ref<'idle' | 'copied' | 'manual'>('idle')

function revealReceiveCard(event: Event) {
  const details = event.currentTarget as HTMLDetailsElement
  if (!details.open) return

  const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
  receiveCard.value?.scrollIntoView?.({
    block: 'start',
    behavior: reducedMotion ? 'auto' : 'smooth',
  })
}

async function copyMobileInstallLink() {
  try {
    await navigator.clipboard.writeText(mobileInstallUrl)
    installCopyStatus.value = 'copied'
  } catch {
    installCopyStatus.value = 'manual'
  }
}

function choose(action: 'choose_clipboard' | 'choose_files') {
  sourcePickerOpen.value = false
  emit('action', action)
}
</script>

<template>
  <main class="snapget-home">
    <header class="brand">
      <img :src="appIcon" alt="" class="brand-mark" />
      <div class="brand-copy">
        <h1>SnapGet</h1>
        <p>Share between phone and computer</p>
      </div>
    </header>

    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />

    <section class="home-card send-card" aria-labelledby="send-heading">
      <div class="section-heading">
        <span class="section-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
            <rect x="6" y="2" width="12" height="20" rx="3" /><path d="M10 5h4M11 19h2" />
          </svg>
        </span>
        <div><h2 id="send-heading">Share to Phone</h2><p>From your computer, in a scan.</p></div>
      </div>

      <p>Choose files or paste from your clipboard, then scan the QR code with your phone.</p>
      <el-button class="primary-action" type="primary" size="large"
        :disabled="!state.ready || busy" :loading="busy" @click="sourcePickerOpen = true">
        <svg class="button-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
          <path d="M4 8h13m-4-4 4 4-4 4M20 16H7m4-4-4 4 4 4" />
        </svg>
        Share to Phone
      </el-button>
    </section>

    <section ref="receiveCard" class="home-card receive-card" aria-labelledby="receive-heading">
      <div class="section-heading">
        <span class="section-icon secondary" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
            <rect x="2" y="3" width="20" height="14" rx="2" /><path d="M8 21h8m-4-4v4" />
          </svg>
        </span>
        <div><h2 id="receive-heading">Receive from Phone</h2><p>Ready when you are.</p></div>
      </div>
      <p>Open SnapGet on your phone, choose what to send, and select this computer under Nearby Computers.</p>
      <div class="computer-status" role="status">
        <span class="status-dot" :class="{ ready: state.ready }" aria-hidden="true"></span>
        <span>{{ state.ready ? state.pc_name : 'Starting SnapGet...' }}</span>
        <span v-if="state.ready" class="status-label">Ready to receive</span>
      </div>
      <details class="mobile-install" @toggle="revealReceiveCard">
        <summary>Get SnapGet on your phone</summary>
        <div class="mobile-install-content">
          <p>Scan with your phone’s camera to install SnapGet.</p>
          <img :src="installQr" class="mobile-install-qr" alt="SnapGet mobile installation QR code" />
          <el-button @click="copyMobileInstallLink">Copy install link</el-button>
          <p class="install-copy-status" aria-live="polite">
            <template v-if="installCopyStatus === 'copied'">Install link copied.</template>
            <template v-else-if="installCopyStatus === 'manual'">Select and copy the link below.</template>
          </p>
          <input v-if="installCopyStatus === 'manual'" :value="mobileInstallUrl" readonly
            class="mobile-install-link" aria-label="SnapGet install link"
            @focus="($event.target as HTMLInputElement).select()" />
        </div>
      </details>
    </section>
    <p class="connection-note">Keep your phone and computer on the same network.</p>

    <el-dialog v-model="sourcePickerOpen" title="Choose Content to Share"
      width="var(--dts-share-dialog-width)" align-center :show-close="!busy">
      <p class="picker-intro">Where would you like to share from?</p>
      <div class="source-options">
        <el-button class="source-option" :disabled="busy" @click="choose('choose_clipboard')">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
            <rect x="7" y="2" width="10" height="4" rx="1" /><path d="M7 4H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2M7 11h10M7 16h7" />
          </svg>
          <span><strong>Paste from Clipboard</strong><small>Text, rich text, images, or copied files</small></span>
        </el-button>
        <el-button class="source-option" :disabled="busy" @click="choose('choose_files')">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Zm0 0v6h6M8 13h8M8 17h5" />
          </svg>
          <span><strong>Choose Files</strong><small>Photos, videos, documents, and more</small></span>
        </el-button>
      </div>
      <template #footer><el-button @click="sourcePickerOpen = false">Cancel</el-button></template>
    </el-dialog>
  </main>
</template>

<style scoped>
.snapget-home { box-sizing: border-box; min-height: 100vh; max-width: var(--dts-share-home-width); margin: 0 auto; padding: var(--dts-space-l); display: flex; flex-direction: column; gap: var(--dts-space-l); }
.brand { display: flex; align-items: center; gap: var(--dts-space-m); padding: var(--dts-space-s) 0; }
.brand-mark { width: var(--dts-share-brand-size); height: var(--dts-share-brand-size); border-radius: var(--dts-radius-l); }
.brand-copy { min-width: 0; }
h1 { margin: 0 0 var(--dts-space-xs); font-size: var(--dts-share-brand-font-size); letter-spacing: var(--dts-share-brand-tracking); }
h2 { margin: 0 0 var(--dts-space-xs); font-size: var(--dts-font-size-xl); }
p { margin: 0; color: var(--dts-color-text-secondary); line-height: 1.6; overflow-wrap: anywhere; }
.brand-copy p { font-size: var(--dts-font-size-s); }
.home-card { display: flex; flex-direction: column; gap: var(--dts-space-m); padding: var(--dts-space-l); border: var(--dts-border-width) solid var(--dts-color-border); border-radius: var(--dts-share-card-radius); background: var(--dts-color-bg-surface); }
.receive-card { scroll-margin-block-start: var(--dts-space-m); }
.section-heading { display: flex; align-items: center; gap: var(--dts-space-m); }
.section-heading p { font-size: var(--dts-font-size-s); }
.section-icon { display: grid; place-items: center; flex-shrink: 0; width: var(--dts-share-icon-size); height: var(--dts-share-icon-size); border-radius: var(--dts-radius-l); color: var(--dts-color-primary); background: var(--dts-color-bg-page); }
.section-icon svg { width: var(--dts-space-l); height: var(--dts-space-l); }
.section-icon.secondary { color: var(--dts-color-text-secondary); }
.primary-action { width: 100%; font-weight: var(--dts-font-weight-semibold); }
.button-icon { width: var(--dts-font-size-xl); height: var(--dts-font-size-xl); margin-right: var(--dts-space-s); }
.computer-status { display: flex; align-items: center; flex-wrap: wrap; gap: var(--dts-space-s); font-size: var(--dts-font-size-xs); overflow-wrap: anywhere; }
.status-dot { width: var(--dts-space-s); height: var(--dts-space-s); border-radius: 50%; background: var(--dts-color-info); }
.status-dot.ready { background: var(--dts-color-success); }
.status-label { color: var(--dts-color-text-muted); }
.mobile-install { border-top: var(--dts-border-width) solid var(--dts-color-border); padding-top: var(--dts-space-m); }
.mobile-install summary { color: var(--dts-color-primary); cursor: pointer; font-weight: var(--dts-font-weight-semibold); }
.mobile-install-content { display: grid; justify-items: center; gap: var(--dts-space-s); margin-top: var(--dts-space-m); text-align: center; }
.mobile-install-qr { box-sizing: border-box; display: block; width: min(100%, var(--dts-backup-qr-size)); aspect-ratio: 1; padding: var(--dts-space-s); background: white; border-radius: var(--dts-radius-m); image-rendering: pixelated; }
.install-copy-status { font-size: var(--dts-font-size-s); }
.mobile-install-link { box-sizing: border-box; width: 100%; padding: var(--dts-space-s); border: var(--dts-border-width) solid var(--dts-color-border); border-radius: var(--dts-radius-s); background: var(--dts-color-bg-surface); color: inherit; font: inherit; font-size: var(--dts-font-size-s); }
.connection-note { text-align: center; font-size: var(--dts-font-size-xs); color: var(--dts-color-text-muted); }
.picker-intro { margin-bottom: var(--dts-space-m); }
.source-options { display: flex; flex-direction: column; gap: var(--dts-space-s); }
.source-option { height: auto; padding: var(--dts-space-m); margin-left: 0; }
.source-option :deep(> span) { width: 100%; gap: var(--dts-space-m); justify-content: flex-start; white-space: normal; text-align: left; }
.source-option svg { width: var(--dts-space-l); height: var(--dts-space-l); color: var(--dts-color-primary); flex-shrink: 0; }
.source-option strong, .source-option small { display: block; line-height: 1.6; }
.source-option small { font-size: var(--dts-font-size-xs); color: var(--dts-color-text-secondary); }
</style>

<!--
Purpose: Present Android sharing flows through accessible Vant controls and unified result cards.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { Button as VanButton, Dialog as VanDialog, Field as VanField, Icon as VanIcon, Loading as VanLoading,
  NoticeBar as VanNoticeBar, Progress as VanProgress, Tag as VanTag, ActionSheet as VanActionSheet,
  showToast } from "vant";
import { htmlPreviewDocument, isTransferActive, isFeatureQueryFailure, receiveSummary, outboundFiles, outboundFileIcon, type ReceivedItem } from "@snapget/core";
import { NativeBridge } from "./native";
import { ApplicationController } from "./controller";
import SettingsPage from "./SettingsPage.vue";
import appIcon from "../../../native/android/app/src/main/res/drawable-nodpi/snapget_icon.png";

const controller = new ApplicationController(new NativeBridge());
const state = controller.state;
const flow = computed(() => state.snapshot.flow);
const summary = computed(() => receiveSummary(flow.value?.items ?? []));
const pin = ref("");
const selectedDevice = ref("");
const sourcePickerOpen = ref(false);
const settingsOpen = ref(false);
const sources = [
  { name: "Choose Photo or Video", source: "photos" as const },
  { name: "Choose File", source: "files" as const },
  { name: "Paste from Clipboard", source: "clipboard" as const },
];
const previews = ref<Record<number, string>>({});
const confirmation = ref<{
  title: string;
  message: string;
  confirmText: string;
  cancelText: string;
  resolve: (confirmed: boolean) => void;
}>();
const dialogOpen = computed(() => !!confirmation.value);
const phases = { checking: "Checking computer compatibility", connecting: "Connecting to computer", pin: "Verify Computer", sending: "Sending", receiving: "Receiving", completed: "Share Complete", partial: "Some items could not be received", failed: "Share Failed", canceled: "Share Canceled" };
const statuses = { pending: "Waiting", downloading: "Receiving", completed: "Complete", failed: "Failed", canceled: "Canceled" };
const payload = computed(() => state.snapshot.inbox.find((item) => item.id === state.selectedPayloadId));
const active = computed(() => isTransferActive(flow.value));
const flowBusy = computed(() => !!flow.value && controller.isFlowBusy(flow.value.id));
const scanDisabled = computed(() => !state.available || state.scanning || state.startingReceive || state.preparingContent);
const flowIcons: Record<string, string> = { completed: "passed", partial: "warning-o", failed: "close", canceled: "revoke" };
const flowIcon = computed(() => flowIcons[flow.value?.phase ?? ""] ?? "exchange");
const percent = (completed: number, total: number) => total > 0 ? Math.min(100, Math.round(completed / total * 100)) : 0;
watch([sourcePickerOpen, settingsOpen, dialogOpen], (open) => { void controller.setOverlayOpen(open.some(Boolean)); });
watch(() => flow.value?.id, () => {
  pin.value = "";
  previews.value = {};
  resolveConfirmation(false);
  settingsOpen.value = false;
  sourcePickerOpen.value = false;
  void nextTick(() => window.scrollTo(0, 0));
});

async function refresh() {
  await controller.connect();
  if (state.available) await controller.discover();
}
async function send() {
  const device = state.snapshot.devices.find((item) => item.id === selectedDevice.value);
  if (payload.value && device) await controller.send(payload.value.id, device);
}
async function selectContent(action: typeof sources[number]) {
  sourcePickerOpen.value = false;
  await controller.selectContent(action.source);
}
async function cancel() {
  const current = flow.value;
  if (current && await confirm("Cancel this share?", "The computer may already have received the item. Check before sending again.")) {
    if (flow.value?.id === current.id && isTransferActive(flow.value)) await controller.action("cancel", { flowId: current.id });
  }
}
function confirm(
  title: string,
  message: string,
  { confirmText = "Confirm", cancelText = "Go Back" } = {},
): Promise<boolean> {
  if (confirmation.value) return Promise.resolve(false);
  return new Promise((resolve) => { confirmation.value = { title, message, confirmText, cancelText, resolve }; });
}
function resolveConfirmation(confirmed: boolean) {
  const current = confirmation.value;
  confirmation.value = undefined;
  current?.resolve(confirmed);
}
async function finish() {
  const current = flow.value;
  if (!current) return;
  const cancelActive = isTransferActive(current);
  if (cancelActive && !await confirm("Cancel this share and go back?", "This stops the current transfer.", {
    confirmText: "Cancel Share and Go Back", cancelText: "Keep Sharing",
  })) return;
  if (flow.value?.id === current.id) await controller.action("finish", { flowId: current.id, cancelActive });
}
async function retrySend() {
  const current = flow.value;
  if (current && (isFeatureQueryFailure(current) || await confirm("Send again?", "Check whether the computer already received the item to avoid sending a duplicate."))) {
    if (flow.value?.id === current.id) await controller.action("retrySend", { flowId: current.id, pairAgain: current.trustInvalid === true });
  }
}
async function confirmPin() {
  if (flow.value) await controller.action("confirmPin", { flowId: flow.value.id, pin: pin.value });
}
async function preview(item: ReceivedItem) {
  const result = await controller.itemAction("previewItem", item.index);
  if (result) previews.value = { ...previews.value, [item.index]: result.url };
}
async function copy(item: ReceivedItem) {
  if (await controller.itemAction("copyItem", item.index)) showToast("Copied");
}
function size(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`;
}
controller.onBack = () => {
  if (sourcePickerOpen.value) { sourcePickerOpen.value = false; return; }
  if (dialogOpen.value) return;
  if (settingsOpen.value) { settingsOpen.value = false; return; }
  if (flow.value) void finish();
};
onMounted(() => {
  document.addEventListener("UniAppJSBridgeReady", refresh);
  if (window.uni) void refresh();
});
onUnmounted(() => {
  document.removeEventListener("UniAppJSBridgeReady", refresh);
  resolveConfirmation(false);
  controller.dispose();
});
</script>

<template>
  <main>
    <header v-if="!settingsOpen" class="brand">
      <img class="brand-mark" :src="appIcon" alt="" width="48" height="48">
      <div class="brand-copy"><h1>SnapGet</h1><p>Share between phone and computer</p></div>
      <VanButton v-if="!flow" class="settings-button" icon="setting-o" aria-label="Settings" @click="settingsOpen = true" />
    </header>
    <VanNoticeBar v-if="!state.available" wrapable role="status">
      Open SnapGet to share. This browser view is a preview.
      <VanButton size="small" plain type="primary" @click="refresh">Connect to App</VanButton>
    </VanNoticeBar>
    <VanNoticeBar v-if="state.error && state.error !== flow?.message" wrapable color="var(--sg-danger)" background="var(--sg-danger-soft)" role="alert">{{ state.error }}</VanNoticeBar>
    <section v-if="state.snapshot.entryError" class="card error-card" role="alert">
      <p>{{ state.snapshot.entryError }}</p>
      <VanButton size="small" plain @click="controller.action('clearError')">OK</VanButton>
    </section>
    <SettingsPage v-if="settingsOpen" :peers="state.snapshot.peers" :busy="!state.available || state.busy || active" @back="settingsOpen = false" @forget="controller.action('forget', { deviceId: $event })" />
    <section v-else-if="flow" :key="flow.id" class="flow" aria-label="Current Share">
      <nav class="flow-navigation" aria-label="Share navigation">
        <VanButton icon="arrow-left" aria-label="Back" plain :disabled="dialogOpen" @click="finish">Back</VanButton>
        <VanButton icon="scan" aria-label="Scan QR Code" plain :disabled="scanDisabled || dialogOpen" @click="controller.scan()">Scan QR Code</VanButton>
      </nav>
      <div class="flow-heading" :class="flow.phase">
        <div class="state-icon" aria-hidden="true"><VanLoading v-if="active && flow.phase !== 'pin'" size="32" /><VanIcon v-else :name="flowIcon" /></div>
        <h2>{{ phases[flow.phase] }}</h2>
        <p class="muted">{{ flow.name }}</p>
        <p v-if="flow.message" class="flow-message" role="status">{{ flow.message }}</p>
      </div>
      <form v-if="flow.phase === 'pin'" class="card pin-card" @submit.prevent="confirmPin">
        <VanIcon class="section-icon" name="desktop-o" size="32" aria-hidden="true" />
        <label for="pin">Enter the four-digit PIN shown on your computer</label>
        <p class="muted">SnapGet will remember this computer after you verify it.</p>
        <VanField id="pin" v-model="pin" type="digit" inputmode="numeric" pattern="[0-9]{4}" maxlength="4" autocomplete="one-time-code" required placeholder="0000" aria-label="Four-digit PIN" />
        <VanButton block type="primary" :loading="flowBusy" :disabled="!/^\d{4}$/.test(pin)" native-type="submit">Confirm and Send</VanButton>
      </form>
      <div v-if="flow.mode === 'send' && flow.phase === 'sending'" class="card">
        <p v-if="flow.itemCount">Sent {{ flow.sentItems ?? 0 }} of {{ flow.itemCount }}</p>
        <VanProgress v-if="flow.total > 0" :percentage="percent(flow.completed, flow.total)" :show-pivot="false" aria-label="Send progress" />
        <p v-if="flow.total > 0" class="muted">{{ size(flow.completed) }} / {{ size(flow.total) }}</p>
      </div>
      <template v-if="flow.mode === 'receive' && flow.items.length">
        <div class="receive-summary">
          <p role="status">Received {{ summary.completed }} of {{ summary.total }}</p>
          <VanProgress :percentage="percent(summary.completed, summary.total)" :show-pivot="false" aria-label="Overall receive progress" />
        </div>
        <ol class="results">
          <li v-for="item in flow.items" :key="item.index">
            <article class="card result-card">
              <div class="item-heading">
                <span class="file-icon" aria-hidden="true"><VanIcon :name="({ text: 'notes-o', html: 'description-o', link: 'link-o', file: 'description-o' })[item.type]" /></span>
                <div class="item-title"><h3>{{ item.filename || ({ text: "Text", html: "Rich Text", link: "Link", file: "File" })[item.type] }}</h3><p v-if="item.size_bytes !== undefined" class="muted">{{ size(item.size_bytes) }}</p></div>
                <VanTag plain :type="item.status === 'completed' ? 'success' : item.status === 'failed' ? 'danger' : 'primary'" role="status">{{ statuses[item.status] }}</VanTag>
              </div>
              <p v-if="item.error" class="error-text" role="alert">{{ item.error }}</p>
              <VanProgress v-if="item.status === 'downloading' && item.total > 0" :percentage="percent(item.completed, item.total)" :show-pivot="false" />
              <template v-if="item.status === 'completed'">
                <p v-if="item.type === 'text' || item.type === 'link'" class="content" :class="{ mono: item.type === 'link' }">{{ item.content }}</p>
                <iframe v-if="item.type === 'html'" sandbox="" :srcdoc="htmlPreviewDocument(item.content ?? '')" title="Rich text preview" />
                <img v-if="previews[item.index]" :src="previews[item.index]" alt="Received image">
                <div class="item-actions">
                  <VanButton v-if="item.type !== 'file'" size="small" plain icon="description-o" @click="copy(item)">Copy</VanButton>
                  <VanButton v-if="item.type === 'link'" size="small" plain icon="link-o" @click="controller.openLink(item.content ?? '')">Open Link</VanButton>
                  <VanButton v-if="item.type === 'file' && /^image\/(png|jpeg|gif|webp|bmp)$/.test(item.content_type ?? '') && !previews[item.index]" size="small" plain icon="photo-o" @click="preview(item)">Preview Image</VanButton>
                  <VanButton size="small" plain type="primary" icon="share-o" @click="controller.itemAction('shareItem', item.index)">Share Item</VanButton>
                </div>
              </template>
              <VanButton v-if="item.status === 'failed' && flow.phase === 'partial'" size="small" plain type="primary" :disabled="flowBusy" @click="controller.action('retryItem', { flowId: flow.id, index: item.index })">Retry Item</VanButton>
            </article>
          </li>
        </ol>
      </template>
      <div class="flow-actions">
        <VanButton v-if="active" block plain :disabled="dialogOpen" @click="cancel">Cancel Share</VanButton>
        <template v-else>
          <VanButton v-if="flow.mode === 'send' && flow.phase === 'failed'" block type="primary" :disabled="flowBusy" @click="retrySend">{{ isFeatureQueryFailure(flow) ? "Retry" : flow.trustInvalid ? "Pair Again and Send" : "Send Again" }}</VanButton>
          <VanButton v-if="flow.mode === 'send' && isFeatureQueryFailure(flow)" block plain :disabled="flowBusy" @click="finish">Back to Computers</VanButton>
          <VanButton v-if="!isFeatureQueryFailure(flow)" block :type="flow.phase === 'failed' && flow.mode === 'send' ? 'default' : 'primary'" :disabled="flowBusy" @click="finish">Done</VanButton>
        </template>
      </div>
    </section>
    <template v-else>
      <section v-if="!state.snapshot.hasSucceeded" class="card welcome">
        <VanIcon name="desktop-o" class="section-icon" size="32" aria-hidden="true" />
        <h2>Get Started</h2>
        <p>Install and open SnapGet on your computer. Connect both devices to the same Wi-Fi network.</p>
        <div class="welcome-step"><VanIcon name="scan" aria-hidden="true" /><p>To receive, scan the QR code on your computer.</p></div>
        <div class="welcome-step"><VanIcon name="share-o" aria-hidden="true" /><p>To send, choose an item here or share it with SnapGet from another app.</p></div>
      </section>
      <section class="card" aria-label="Receive from Computer">
        <h2>Receive from Computer</h2><p class="muted">Scan the QR code shown on your computer.</p>
        <VanButton block type="primary" icon="scan" :disabled="scanDisabled" @click="controller.scan()">Scan QR Code</VanButton>
        <article v-if="state.linkAwaitingRetry" class="pending-link">
          <p>Couldn’t start receiving this share.</p>
          <div class="item-actions">
            <VanButton size="small" type="primary" :disabled="state.busy || state.scanning" @click="controller.receiveLink(state.linkAwaitingRetry)">Retry Receive</VanButton>
            <VanButton size="small" plain :disabled="state.busy || state.scanning" @click="controller.action('dismissLink', { link: state.linkAwaitingRetry })">Ignore</VanButton>
          </div>
        </article>
      </section>
      <section class="card" aria-label="Send to Computer">
        <div class="send-heading"><h2>Send to Computer</h2><VanButton size="small" plain type="primary" icon="plus" :disabled="!state.available || state.busy || !!payload" @click="sourcePickerOpen = true">Choose Content</VanButton></div>
        <div v-if="state.preparingContent && !payload" class="content-loading" role="status">
          <VanLoading size="20" aria-hidden="true" />
          <span>Preparing content…</span>
        </div>
        <p v-else-if="!payload" class="muted">Choose a photo, video, or file, or paste from the clipboard. You can also share to SnapGet from another app.</p>
        <p v-else class="muted">You can send one item at a time. Tap × to choose something else.</p>
        <article v-if="payload" class="outbound">
          <div class="outbound-heading">
            <span>{{ ({ image: "Image", file: "File", link: "Link", text: "Text" })[payload.type] }}</span>
            <VanButton class="remove-content" size="small" plain icon="cross" aria-label="Remove Pending Item" :disabled="state.busy" @click="controller.action('dismiss', { id: payload.id })" />
          </div>
          <p v-if="payload.text" class="content outbound-text" :class="{ mono: payload.type === 'link' }">{{ payload.text }}</p>
          <ul v-if="outboundFiles(payload).length" class="outbound-files">
            <li v-for="file in outboundFiles(payload)" :key="file.handle">
              <img v-if="file.previewUrl" :src="file.previewUrl" :alt="file.filename" loading="lazy">
              <span v-else class="file-icon" aria-hidden="true"><VanIcon :name="outboundFileIcon(file)" /></span>
              <div class="item-title"><h3>{{ file.filename }}</h3><p class="muted">{{ size(file.sizeBytes) }}</p></div>
              <p v-if="file.previewText" class="content outbound-text">{{ file.previewText }}</p>
            </li>
          </ul>
          <p v-if="payload.ignored" class="ignored">Only the selected attachment will be sent. Skipped {{ payload.ignored }} accompanying {{ payload.ignored === 1 ? "item" : "items" }}.</p>
        </article>
        <div class="search-heading"><h3>Nearby Computers</h3><VanButton size="small" plain icon="replay" :disabled="!state.available" @click="controller.discover()">Search Again</VanButton></div>
        <div v-if="state.searching" class="empty-state" role="status"><VanLoading size="24" /><p>Searching for nearby computers…</p></div>
        <div v-else-if="!state.snapshot.devices.length" class="empty-state"><VanIcon name="desktop-o" size="36" aria-hidden="true" /><p>No computers found. Open SnapGet on your computer and connect both devices to the same network.</p></div>
        <p v-if="state.discoveryError" class="error-text" role="alert">{{ state.discoveryError }}</p>
        <label v-for="device in state.snapshot.devices" :key="device.id" class="choice" :class="{ selected: selectedDevice === device.id }">
          <input v-model="selectedDevice" type="radio" name="device" :value="device.id">
          <VanIcon name="desktop-o" class="section-icon" size="24" aria-hidden="true" />
          <span>{{ device.name }} · {{ device.hosts.join(", ") }}</span>
        </label>
        <VanButton block type="primary" icon="exchange" :disabled="!payload || !state.snapshot.devices.some(device => device.id === selectedDevice) || state.busy" @click="send">Send to Selected Computer</VanButton>
      </section>
    </template>
    <VanActionSheet v-model:show="sourcePickerOpen" :actions="sources" title="Choose Content to Send" cancel-text="Cancel" close-on-click-action safe-area-inset-bottom @select="selectContent" />
    <VanDialog :show="dialogOpen" :title="confirmation?.title" :message="confirmation?.message" show-cancel-button
      :confirm-button-text="confirmation?.confirmText" :cancel-button-text="confirmation?.cancelText" teleport="body"
      @confirm="resolveConfirmation(true)" @update:show="resolveConfirmation(false)" />
  </main>
</template>

<!--
Purpose: Present Android sharing flows through accessible Vant controls and unified result cards.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { Button as VanButton, Field as VanField, Icon as VanIcon, Loading as VanLoading,
  NoticeBar as VanNoticeBar, Progress as VanProgress, Tag as VanTag, ActionSheet as VanActionSheet,
  showConfirmDialog, showToast } from "vant";
import { htmlPreviewDocument, isTransferActive, receiveSummary, outboundFiles, outboundFileIcon, type ReceivedItem } from "@snapget/core";
import { NativeBridge } from "./native";
import { ApplicationController } from "./controller";

const controller = new ApplicationController(new NativeBridge());
const state = controller.state;
const flow = computed(() => state.snapshot.flow);
const summary = computed(() => receiveSummary(flow.value?.items ?? []));
const pin = ref("");
const linkInput = ref("");
const selectedDevice = ref("");
const sourcePickerOpen = ref(false);
const sources = [
  { name: "从相册选照片", source: "photos" as const },
  { name: "从文件 App 选文件", source: "files" as const },
  { name: "粘贴剪贴板内容", source: "clipboard" as const },
];
const previews = ref<Record<number, string>>({});
const dialogOpen = ref(false);
const phases = { connecting: "正在连接电脑", pin: "验证电脑", sending: "正在发送", receiving: "正在接收", completed: "分享完成", partial: "部分内容接收失败", failed: "分享失败", canceled: "分享已取消" };
const statuses = { pending: "等待接收", downloading: "接收中", completed: "已完成", failed: "失败", canceled: "已取消" };
const payload = computed(() => state.snapshot.inbox.find((item) => item.id === state.selectedPayloadId));
const active = computed(() => isTransferActive(flow.value));
const flowIcons: Record<string, string> = { completed: "passed", partial: "warning-o", failed: "close", canceled: "revoke" };
const flowIcon = computed(() => flowIcons[flow.value?.phase ?? ""] ?? "exchange");
const percent = (completed: number, total: number) => total > 0 ? Math.min(100, Math.round(completed / total * 100)) : 0;
watch(sourcePickerOpen, (open) => { void controller.setOverlayOpen(open); });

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
  if (current && await confirm("取消当前分享？", "正在发送的内容可能已到达电脑，重新发送前请先核对。")) {
    if (flow.value?.id === current.id && isTransferActive(flow.value)) await controller.action("cancel", { flowId: current.id });
  }
}
async function confirm(title: string, message: string) {
  if (dialogOpen.value) return false;
  dialogOpen.value = true;
  try {
    await showConfirmDialog({ title, message, confirmButtonText: "确认", cancelButtonText: "继续保留" });
    return true;
  } catch {
    return false;
  } finally { dialogOpen.value = false; }
}
async function finish() {
  if (flow.value) await controller.action("finish", { flowId: flow.value.id });
  pin.value = "";
  previews.value = {};
}
async function retrySend() {
  const current = flow.value;
  if (current && await confirm("重新发送？", "请先核对电脑是否已收到内容。重新发送可能造成重复。")) {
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
  if (await controller.itemAction("copyItem", item.index)) showToast("已复制");
}
function size(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`;
}
controller.onBack = () => {
  if (sourcePickerOpen.value) { sourcePickerOpen.value = false; return; }
  if (dialogOpen.value) return;
  if (active.value) void cancel();
  else if (flow.value) void finish();
};
onMounted(() => {
  document.addEventListener("UniAppJSBridgeReady", refresh);
  if (window.uni) void refresh();
});
onUnmounted(() => {
  document.removeEventListener("UniAppJSBridgeReady", refresh);
  controller.dispose();
});
</script>

<template>
  <main>
    <header class="brand">
      <span class="brand-mark" aria-hidden="true"><VanIcon name="exchange" /></span>
      <div><h1>SnapGet</h1><p>手机与电脑，直接分享</p></div>
      <VanTag plain type="primary">局域网</VanTag>
    </header>
    <VanNoticeBar v-if="!state.available" wrapable role="status">
      请在 SnapGet Android App 中使用。浏览器可预览页面。
      <VanButton size="small" plain type="primary" @click="refresh">连接应用</VanButton>
    </VanNoticeBar>
    <VanNoticeBar v-if="state.error" wrapable color="var(--sg-danger)" background="var(--sg-danger-soft)" role="alert">{{ state.error }}</VanNoticeBar>
    <section v-if="state.snapshot.entryError" class="card error-card" role="alert">
      <p>{{ state.snapshot.entryError }}</p>
      <VanButton size="small" plain @click="controller.action('clearError')">知道了</VanButton>
    </section>
    <section v-if="flow" class="flow" aria-label="当前分享">
      <div class="flow-heading" :class="flow.phase">
        <div class="state-icon" aria-hidden="true"><VanLoading v-if="active && flow.phase !== 'pin'" size="32" /><VanIcon v-else :name="flowIcon" /></div>
        <h2>{{ phases[flow.phase] }}</h2>
        <p class="muted">{{ flow.name }}</p>
        <p v-if="flow.message" class="flow-message" role="status">{{ flow.message }}</p>
      </div>
      <form v-if="flow.phase === 'pin'" class="card pin-card" @submit.prevent="confirmPin">
        <VanIcon class="section-icon" name="desktop-o" size="32" aria-hidden="true" />
        <label for="pin">输入电脑上显示的四位 PIN</label>
        <p class="muted">首次验证后，这台电脑将保存到信任列表。</p>
        <VanField id="pin" v-model="pin" type="digit" inputmode="numeric" pattern="[0-9]{4}" maxlength="4" autocomplete="one-time-code" required placeholder="0000" aria-label="四位 PIN" />
        <VanButton block type="primary" :loading="state.busy" :disabled="!/^\d{4}$/.test(pin)" native-type="submit">确认并发送</VanButton>
      </form>
      <div v-if="flow.mode === 'send' && flow.phase === 'sending'" class="card">
        <p v-if="flow.itemCount">已发送 {{ flow.sentItems ?? 0 }} / {{ flow.itemCount }} 项</p>
        <VanProgress v-if="flow.total > 0" :percentage="percent(flow.completed, flow.total)" :show-pivot="false" aria-label="发送进度" />
        <p v-if="flow.total > 0" class="muted">{{ size(flow.completed) }} / {{ size(flow.total) }}</p>
      </div>
      <template v-if="flow.mode === 'receive' && flow.items.length">
        <div class="receive-summary">
          <p role="status">已完成 {{ summary.completed }} / {{ summary.total }} 项</p>
          <VanProgress :percentage="percent(summary.completed, summary.total)" :show-pivot="false" aria-label="接收总进度" />
        </div>
        <ol class="results">
          <li v-for="item in flow.items" :key="item.index">
            <article class="card result-card">
              <div class="item-heading">
                <span class="file-icon" aria-hidden="true"><VanIcon :name="({ text: 'notes-o', html: 'description-o', link: 'link-o', file: 'description-o' })[item.type]" /></span>
                <div class="item-title"><h3>{{ item.filename || ({ text: "文本", html: "富文本", link: "链接", file: "文件" })[item.type] }}</h3><p v-if="item.size_bytes !== undefined" class="muted">{{ size(item.size_bytes) }}</p></div>
                <VanTag plain :type="item.status === 'completed' ? 'success' : item.status === 'failed' ? 'danger' : 'primary'" role="status">{{ statuses[item.status] }}</VanTag>
              </div>
              <p v-if="item.error" class="error-text" role="alert">{{ item.error }}</p>
              <VanProgress v-if="item.status === 'downloading' && item.total > 0" :percentage="percent(item.completed, item.total)" :show-pivot="false" />
              <template v-if="item.status === 'completed'">
                <p v-if="item.type === 'text' || item.type === 'link'" class="content" :class="{ mono: item.type === 'link' }">{{ item.content }}</p>
                <iframe v-if="item.type === 'html'" sandbox="" :srcdoc="htmlPreviewDocument(item.content ?? '')" title="富文本预览" />
                <img v-if="previews[item.index]" :src="previews[item.index]" alt="收到的图片">
                <div class="item-actions">
                  <VanButton v-if="item.type !== 'file'" size="small" plain icon="description-o" @click="copy(item)">复制</VanButton>
                  <VanButton v-if="item.type === 'link'" size="small" plain icon="link-o" @click="controller.openLink(item.content ?? '')">打开链接</VanButton>
                  <VanButton v-if="item.type === 'file' && /^image\/(png|jpeg|gif|webp|bmp)$/.test(item.content_type ?? '') && !previews[item.index]" size="small" plain icon="photo-o" @click="preview(item)">预览图片</VanButton>
                  <VanButton size="small" plain type="primary" icon="share-o" @click="controller.itemAction('shareItem', item.index)">分享此项</VanButton>
                </div>
              </template>
              <VanButton v-if="item.status === 'failed' && flow.phase === 'partial'" size="small" plain type="primary" :disabled="state.busy" @click="controller.action('retryItem', { flowId: flow.id, index: item.index })">重试此项</VanButton>
            </article>
          </li>
        </ol>
      </template>
      <div class="flow-actions">
        <VanButton v-if="active" block plain :disabled="dialogOpen" @click="cancel">取消分享</VanButton>
        <template v-else>
          <VanButton v-if="flow.mode === 'send' && flow.phase === 'failed'" block type="primary" :disabled="state.busy" @click="retrySend">{{ flow.trustInvalid ? "重新配对并发送" : "核对电脑后重新发送" }}</VanButton>
          <VanButton block :type="flow.phase === 'failed' && flow.mode === 'send' ? 'default' : 'primary'" @click="finish">完成并返回</VanButton>
        </template>
      </div>
    </section>
    <template v-else>
      <section v-if="!state.snapshot.hasSucceeded" class="card welcome">
        <VanIcon name="desktop-o" class="section-icon" size="32" aria-hidden="true" />
        <h2>开始使用</h2>
        <p>在电脑安装并打开 SnapGet，将手机和电脑连接到同一 Wi-Fi。</p>
        <div class="welcome-step"><VanIcon name="scan" aria-hidden="true" /><p>电脑发到手机：扫描电脑上的分享二维码。</p></div>
        <div class="welcome-step"><VanIcon name="share-o" aria-hidden="true" /><p>手机发到电脑：选择照片、文件或粘贴内容，也可以从其他应用分享给 SnapGet。</p></div>
      </section>
      <section class="card" aria-label="接收电脑分享">
        <h2>接收电脑分享</h2><p class="muted">扫描电脑二维码，即可领取内容。</p>
        <VanButton block type="primary" icon="scan" :disabled="!state.available || state.busy" @click="controller.scan()">扫描二维码</VanButton>
        <form class="link-form" @submit.prevent="controller.receiveLink(linkInput)">
          <VanField id="share-link" v-model="linkInput" type="url" required label="或粘贴 SnapGet 分享链接" label-align="top" placeholder="https://dl.boldman.net/share?…" />
          <VanButton block plain type="primary" native-type="submit" :disabled="!state.available || state.busy || !linkInput.trim()">领取分享</VanButton>
        </form>
        <article v-for="link in state.snapshot.links" :key="link" class="pending-link">
          <p>收到电脑分享链接</p>
          <div class="item-actions">
            <VanButton size="small" type="primary" :disabled="state.busy" @click="controller.receiveLink(link)">领取</VanButton>
            <VanButton size="small" plain @click="controller.action('dismissLink', { link })">忽略</VanButton>
          </div>
        </article>
      </section>
      <section class="card" aria-label="发送到电脑">
        <div class="send-heading"><h2>发送到电脑</h2><VanButton size="small" plain type="primary" icon="plus" :disabled="!state.available || state.busy" @click="sourcePickerOpen = true">选择内容</VanButton></div>
        <p v-if="!state.snapshot.inbox.length" class="muted">选择照片、文件或粘贴剪贴板内容，预览后选择电脑发送。也支持其他应用的系统分享。</p>
        <article v-for="entry in state.snapshot.inbox" :key="entry.id" class="outbound" :class="{ selected: state.selectedPayloadId === entry.id }">
          <div class="outbound-heading">
            <label><input v-model="state.selectedPayloadId" type="radio" name="payload" :value="entry.id">
              <span>{{ entry.type === "image" ? `${outboundFiles(entry).length} 张图片` : entry.type === "file" ? `${outboundFiles(entry).length} 个文件` : entry.type === "link" ? "链接" : "文本" }}</span>
            </label>
            <VanButton size="small" plain :disabled="state.busy" @click="controller.action('dismiss', { id: entry.id })">移除</VanButton>
          </div>
          <p v-if="entry.text" class="content outbound-text" :class="{ mono: entry.type === 'link' }">{{ entry.text }}</p>
          <ul v-if="outboundFiles(entry).length" class="outbound-files">
            <li v-for="file in outboundFiles(entry)" :key="file.handle">
              <img v-if="file.previewUrl" :src="file.previewUrl" :alt="file.filename" loading="lazy">
              <span v-else class="file-icon" aria-hidden="true"><VanIcon :name="outboundFileIcon(file)" /></span>
              <div class="item-title"><h3>{{ file.filename }}</h3><p class="muted">{{ size(file.sizeBytes) }}</p></div>
              <p v-if="file.previewText" class="content outbound-text">{{ file.previewText }}</p>
            </li>
          </ul>
          <p v-if="entry.ignored" class="ignored">本次另有 {{ entry.ignored }} 项未加入发送内容（附件优先，每次最多 10 项）。</p>
        </article>
        <div class="search-heading"><h3>附近的电脑</h3><VanButton size="small" plain icon="replay" :disabled="!state.available" @click="controller.discover()">重新搜索电脑</VanButton></div>
        <div v-if="state.searching" class="empty-state" role="status"><VanLoading size="24" /><p>正在搜索局域网中的电脑…</p></div>
        <div v-else-if="!state.snapshot.devices.length" class="empty-state"><VanIcon name="desktop-o" size="36" aria-hidden="true" /><p>尚未发现电脑。请确认 SnapGet 已打开，且两台设备在同一局域网。</p></div>
        <p v-if="state.discoveryError" class="error-text" role="alert">{{ state.discoveryError }}</p>
        <label v-for="device in state.snapshot.devices" :key="device.id" class="choice" :class="{ selected: selectedDevice === device.id }">
          <input v-model="selectedDevice" type="radio" name="device" :value="device.id">
          <VanIcon name="desktop-o" class="section-icon" size="24" aria-hidden="true" />
          <span>{{ device.name }} · {{ device.hosts.join("、") }}</span>
        </label>
        <VanButton block type="primary" icon="exchange" :disabled="!payload || !state.snapshot.devices.some(device => device.id === selectedDevice) || state.busy" @click="send">发送到选中的电脑</VanButton>
      </section>
      <section class="card" aria-label="信任设备">
        <div class="search-heading"><h2>已信任的电脑</h2><VanTag plain>{{ state.snapshot.peers.length }} 台</VanTag></div>
        <p v-if="!state.snapshot.peers.length" class="muted">首次发送时输入电脑显示的 PIN，之后可免输 PIN 分享。</p>
        <article v-for="peer in state.snapshot.peers" :key="peer.deviceId" class="peer">
          <div class="item-heading"><span class="file-icon" aria-hidden="true"><VanIcon name="desktop-o" /></span><div class="item-title"><h3>{{ peer.name }}</h3><p class="mono muted">{{ peer.deviceId }}</p></div></div>
          <VanButton size="small" plain type="danger" @click="controller.action('forget', { deviceId: peer.deviceId })">删除本地信任</VanButton>
        </article>
        <p v-if="state.snapshot.peers.length" class="muted footnote">删除后，下次向这台电脑发送时需要重新验证 PIN。</p>
      </section>
      <footer><VanIcon name="shield-o" aria-hidden="true" /> 内容通过局域网直接传输，无需账号。</footer>
    </template>
    <VanActionSheet v-model:show="sourcePickerOpen" :actions="sources" title="选择发送内容" cancel-text="取消" close-on-click-action safe-area-inset-bottom @select="selectContent" />
  </main>
</template>

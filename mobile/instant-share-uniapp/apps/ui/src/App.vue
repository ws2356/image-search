<!--
Purpose: Make every Android share state operable before the separately gated Vant visual phase.
Author: GPT-6 (Codex)
Created: 2026-12-05
-->
<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { htmlPreviewDocument, isTransferActive, receiveSummary, type ReceivedItem } from "@snapget/core";
import { NativeBridge } from "./native";
import { ApplicationController } from "./controller";

const controller = new ApplicationController(new NativeBridge());
const state = controller.state;
const flow = computed(() => state.snapshot.flow);
const summary = computed(() => receiveSummary(flow.value?.items ?? []));
const pin = ref("");
const linkInput = ref("");
const selectedPayload = ref("");
const selectedDevice = ref("");
const previews = ref<Record<number, string>>({});
const phases = { connecting: "正在连接电脑", pin: "验证电脑", sending: "正在发送", receiving: "正在接收", completed: "分享完成", partial: "部分内容接收失败", failed: "分享失败", canceled: "分享已取消" };
const statuses = { pending: "等待接收", downloading: "接收中", completed: "已完成", failed: "失败", canceled: "已取消" };
const payload = computed(() => state.snapshot.inbox.find((item) => item.id === selectedPayload.value));

async function refresh() {
  await controller.connect();
  if (state.available) await controller.discover();
}
async function send() {
  const device = state.snapshot.devices.find((item) => item.id === selectedDevice.value);
  if (payload.value && device) await controller.send(payload.value.id, device);
}
async function cancel() {
  if (flow.value && window.confirm("取消当前分享？正在发送的内容可能已到达电脑，重新发送前请先核对。")) {
    await controller.action("cancel", { flowId: flow.value.id });
  }
}
async function finish() {
  if (flow.value) await controller.action("finish", { flowId: flow.value.id });
  pin.value = "";
  previews.value = {};
}
async function retrySend() {
  if (flow.value && window.confirm("请先核对电脑是否已收到内容。重新发送可能造成重复，是否继续？")) {
    await controller.action("retrySend", { flowId: flow.value.id, pairAgain: flow.value.trustInvalid === true });
  }
}
async function confirmPin() {
  if (flow.value) await controller.action("confirmPin", { flowId: flow.value.id, pin: pin.value });
}
async function preview(item: ReceivedItem) {
  const result = await controller.itemAction("previewItem", item.index);
  if (result) previews.value = { ...previews.value, [item.index]: result.url };
}
function size(bytes: number) {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`;
}
controller.onBack = () => {
  if (isTransferActive(flow.value)) void cancel();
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
    <header><h1>SnapGet</h1><p>与电脑在同一局域网内直接分享。</p></header>
    <aside v-if="!state.available" role="status">
      <p>请在 SnapGet Android App 中使用。浏览器可预览页面。</p>
      <button @click="refresh">连接应用</button>
    </aside>
    <p v-if="state.error" role="alert">{{ state.error }}</p>
    <section v-if="state.snapshot.entryError" role="alert">
      <p>{{ state.snapshot.entryError }}</p>
      <button @click="controller.action('clearError')">知道了</button>
    </section>
    <section v-if="flow" aria-label="当前分享">
      <h2>{{ phases[flow.phase] }}</h2>
      <p>{{ flow.name }}</p>
      <p v-if="flow.message" role="status">{{ flow.message }}</p>
      <form v-if="flow.phase === 'pin'" @submit.prevent="confirmPin">
        <label for="pin">输入电脑上显示的四位 PIN</label>
        <input id="pin" v-model="pin" inputmode="numeric" pattern="[0-9]{4}" maxlength="4" autocomplete="one-time-code" required>
        <button :disabled="state.busy || !/^\d{4}$/.test(pin)" type="submit">确认并发送</button>
      </form>
      <template v-if="flow.mode === 'send' && flow.phase === 'sending'">
        <p v-if="flow.itemCount">已发送 {{ flow.sentItems ?? 0 }} / {{ flow.itemCount }} 张图片</p>
        <progress v-if="flow.total > 0" :value="flow.completed" :max="flow.total" />
        <p v-if="flow.total > 0">{{ size(flow.completed) }} / {{ size(flow.total) }}</p>
      </template>
      <template v-if="flow.mode === 'receive' && flow.items.length">
        <p role="status">已完成 {{ summary.completed }} / {{ summary.total }} 项</p>
        <progress :value="summary.completed" :max="summary.total" aria-label="接收总进度" />
        <ol class="results">
          <li v-for="item in flow.items" :key="item.index">
            <article>
              <h3>{{ item.filename || ({ text: "文本", html: "富文本", link: "链接", file: "文件" })[item.type] }}</h3>
              <p role="status">{{ statuses[item.status] }}</p>
              <p v-if="item.error" role="alert">{{ item.error }}</p>
              <progress v-if="item.status === 'downloading' && item.total > 0" :value="item.completed" :max="item.total" />
              <p v-if="item.size_bytes">{{ size(item.size_bytes) }}</p>
              <template v-if="item.status === 'completed'">
                <p v-if="item.type === 'text' || item.type === 'link'" class="content">{{ item.content }}</p>
                <iframe v-if="item.type === 'html'" sandbox="" :srcdoc="htmlPreviewDocument(item.content ?? '')" title="富文本预览" />
                <img v-if="previews[item.index]" :src="previews[item.index]" alt="收到的图片">
                <button v-if="item.type !== 'file'" @click="controller.itemAction('copyItem', item.index)">复制</button>
                <button v-if="item.type === 'link'" @click="controller.openLink(item.content ?? '')">打开链接</button>
                <button v-if="item.type === 'file' && /^image\/(png|jpeg|gif|webp|bmp)$/.test(item.content_type ?? '') && !previews[item.index]" @click="preview(item)">预览图片</button>
                <button @click="controller.itemAction('shareItem', item.index)">分享此项</button>
              </template>
              <button v-if="item.status === 'failed' && flow.phase === 'partial'" :disabled="state.busy" @click="controller.action('retryItem', { flowId: flow.id, index: item.index })">重试此项</button>
            </article>
          </li>
        </ol>
      </template>
      <button v-if="isTransferActive(flow)" @click="cancel">取消分享</button>
      <template v-else>
        <button v-if="flow.mode === 'send' && flow.phase === 'failed'" :disabled="state.busy" @click="retrySend">{{ flow.trustInvalid ? "重新配对并发送" : "核对电脑后重新发送" }}</button>
        <button @click="finish">完成并返回</button>
      </template>
    </section>
    <template v-else>
      <section v-if="!state.snapshot.hasSucceeded">
        <h2>开始使用</h2>
        <p>在电脑安装并打开 SnapGet，将手机和电脑连接到同一 Wi-Fi。</p>
        <p>电脑发到手机：扫描电脑上的分享二维码。手机发到电脑：在相册或其他应用中选择内容，通过系统分享选择 SnapGet。</p>
      </section>
      <section aria-label="接收电脑分享">
        <h2>接收电脑分享</h2>
        <button :disabled="!state.available || state.busy" @click="controller.scan">扫描二维码</button>
        <form @submit.prevent="controller.receiveLink(linkInput)">
          <label for="share-link">或粘贴 SnapGet 分享链接</label>
          <input id="share-link" v-model="linkInput" type="url" required placeholder="https://dl.boldman.net/share?…">
          <button type="submit" :disabled="!state.available || state.busy">领取分享</button>
        </form>
        <article v-for="link in state.snapshot.links" :key="link">
          <p>收到电脑分享链接</p>
          <button :disabled="state.busy" @click="controller.receiveLink(link)">领取</button>
          <button @click="controller.action('dismissLink', { link })">忽略</button>
        </article>
      </section>
      <section aria-label="发送到电脑">
        <h2>发送到电脑</h2>
        <p v-if="!state.snapshot.inbox.length">从相册、浏览器或其他应用的系统分享菜单选择 SnapGet。支持文本、链接和最多 10 张图片。</p>
        <label v-for="entry in state.snapshot.inbox" :key="entry.id" class="choice">
          <input v-model="selectedPayload" type="radio" name="payload" :value="entry.id">
          <span>{{ entry.type === "image" ? `${entry.images?.length ?? 0} 张图片` : entry.text }}</span>
          <span v-if="entry.ignored">按文本、链接、图片的优先规则，另有 {{ entry.ignored }} 项不会发送。</span>
          <button @click.prevent="controller.action('dismiss', { id: entry.id })">移除</button>
        </label>
        <button :disabled="!state.available" @click="controller.discover">重新搜索电脑</button>
        <p v-if="state.searching" role="status">正在搜索局域网中的电脑…</p>
        <p v-else-if="!state.snapshot.devices.length">尚未发现电脑。请确认 SnapGet 已打开，且两台设备在同一局域网。</p>
        <p v-if="state.discoveryError" role="alert">{{ state.discoveryError }}</p>
        <label v-for="device in state.snapshot.devices" :key="device.id" class="choice">
          <input v-model="selectedDevice" type="radio" name="device" :value="device.id">
          <span>{{ device.name }} · {{ device.hosts.join("、") }}</span>
        </label>
        <button :disabled="!payload || !selectedDevice || state.busy" @click="send">发送到选中的电脑</button>
      </section>
      <section aria-label="信任设备">
        <h2>已信任的电脑</h2>
        <p v-if="!state.snapshot.peers.length">首次发送时输入电脑显示的 PIN，之后可免输 PIN 分享。</p>
        <article v-for="peer in state.snapshot.peers" :key="peer.deviceId">
          <h3>{{ peer.name }}</h3>
          <p>{{ peer.deviceId }}</p>
          <button @click="controller.action('forget', { deviceId: peer.deviceId })">删除本地信任</button>
        </article>
      </section>
    </template>
  </main>
</template>

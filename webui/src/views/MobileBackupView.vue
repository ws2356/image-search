<!-- Give album backup a persistent desktop home independent of pairing dialogs.
     Author: Codex
     Created: 2026-11-29 -->
<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { api, ApiError } from '../api/client'
import type { MobileBackupFolder, MobileUsbSupport } from '../api/types'
import { useMobileBackupStore } from '../stores/mobileBackup'
import { useEventsStore } from '../stores/events'
import { hasShellApi, pickFolder, shellApi } from '../shell/bridge'

const store = useMobileBackupStore()
const events = useEventsStore()
const route = useRoute()
const router = useRouter()
const destination = ref('')
const selectedFolderId = ref(typeof route.query.folder_id === 'string' ? route.query.folder_id : '')
const usbSupport = ref<MobileUsbSupport | null>(null)
const usbBusy = ref(false)
const usbError = ref('')
const now = ref(Date.now())
let timer: ReturnType<typeof setInterval> | undefined
let disposed = false

const selectedFolder = computed(() => store.folders.find((folder) => folder.folder_id === selectedFolderId.value))
const remaining = computed(() => store.pairing
  ? Math.max(0, Math.ceil((Date.parse(store.pairing.expires_at) - now.value) / 1000))
  : 0)
const countdown = computed(() => `${Math.floor(remaining.value / 60)}:${String(remaining.value % 60).padStart(2, '0')}`)
const pairingTitle = computed(() => {
  if (store.pairing?.state === 'accepted') return '已配对，请在手机上开始备份'
  if (store.pairing?.mismatch) return '请确认这部手机的备份位置'
  if (store.pairing?.state === 'pairing_mismatched') return '正在处理配对确认…'
  if (store.pairing?.state === 'pairing_stopped') return '配对已取消'
  if (store.pairing?.state === 'rejected') return '配对失败，请刷新二维码重试'
  if (!remaining.value) return '二维码已过期，请刷新'
  return '用 AuBackup 扫描二维码'
})

async function loadUsbSupport() {
  usbBusy.value = true
  usbError.value = ''
  try {
    usbSupport.value = await api.getMobileUsbSupport()
  } catch (reason) {
    usbError.value = reason instanceof ApiError && typeof reason.detail === 'string'
      ? reason.detail
      : '无法检查 USB 支持，请重试'
  } finally {
    usbBusy.value = false
  }
}

async function installUsbSupport() {
  try {
    await ElMessageBox.confirm('将启动 Apple 手机 USB 支持组件安装程序，可能需要系统管理员授权。安装完成后请重新检查。', '安装 USB 支持', {
      confirmButtonText: '安装', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  usbBusy.value = true
  usbError.value = ''
  try {
    await api.installMobileUsbSupport()
    await loadUsbSupport()
  } catch {
    usbError.value = '无法启动安装程序，请检查安装资源或查看日志'
  } finally {
    usbBusy.value = false
  }
}

async function chooseDestination() {
  try {
    const path = await pickFolder()
    if (path) destination.value = path
  } catch {
    store.error = '无法选择保存位置，请重试或输入目录路径'
  }
}

async function startBackup(folderId = selectedFolderId.value) {
  if (folderId && !store.folders.some((folder) => folder.folder_id === folderId)) {
    store.error = '该备份目录已被移除，请重新选择'
    return
  }
  await store.start(folderId ? undefined : destination.value.trim(), folderId || undefined)
}

async function cancelPairing() {
  const pairing = store.pairing
  if (!pairing) return
  if (pairing.state === 'pairing_stopped') {
    await store.cancel(pairing.session_id)
    return
  }
  try {
    await ElMessageBox.confirm('取消后，当前二维码将失效，需要重新扫码配对。', '取消配对', {
      confirmButtonText: '取消配对', cancelButtonText: '继续配对', type: 'warning',
    })
  } catch {
    return
  }
  await store.cancel(pairing.session_id)
}

async function stopBackup(folder: MobileBackupFolder) {
  if (!folder.session_id) return
  try {
    await ElMessageBox.confirm(`停止“${folder.device_name}”的备份？已保存的照片会保留。`, '停止备份', {
      confirmButtonText: '停止备份', cancelButtonText: '继续备份', type: 'warning',
    })
  } catch {
    return
  }
  await store.stop(folder.session_id)
}

async function openFolder(path: string) {
  try {
    await shellApi()?.open_folder(path)
  } catch {
    store.error = '无法打开备份目录，请确认目录仍存在'
  }
}

function statusLabel(status: string | null) {
  return ({
    paired: '等待手机开始备份', transferring: '正在备份', completed: '备份完成',
    failed: '备份失败', stopped_by_mobile: '已停止', stopped_by_user: '已停止',
  } as Record<string, string>)[status ?? ''] ?? '尚未备份'
}

function progress(folder: MobileBackupFolder) {
  return folder.total_assets > 0 ? Math.min(100, Math.floor(folder.transferred_count * 100 / folder.total_assets)) : 0
}

function formatDate(value: string | null) {
  return value ? new Date(value).toLocaleString('zh-CN') : '暂无成功备份'
}

const unsubscribe = events.onEvent((event) => {
  if (event === 'mobile_transfer_disk_full') store.error = '备份磁盘空间不足，请释放空间后再次备份'
  if (['mobile_transfer_started', 'status_refreshed'].includes(event)) void store.refresh()
})

onMounted(async () => {
  await Promise.all([store.refresh(), loadUsbSupport()])
  if (disposed) return
  destination.value = store.snapshot?.destination_parent ?? ''
  timer = setInterval(() => {
    now.value = Date.now()
    void store.refresh()
  }, 1000)
})

onUnmounted(() => {
  disposed = true
  if (timer) clearInterval(timer)
  unsubscribe()
})
</script>

<template>
  <section class="backup-page" data-focus-region tabindex="-1" aria-label="手机相册备份">
    <header class="backup-header">
      <div>
        <h1>手机相册备份</h1>
        <p>将 iPhone、iPad 或 Android 相册保存到电脑，备份后的照片可直接浏览和搜索。</p>
      </div>
      <el-button data-command="refresh" :loading="store.loading" @click="store.refresh">刷新</el-button>
    </header>

    <el-alert v-if="store.error" :title="store.error" type="error" show-icon @close="store.error = null" />

    <el-card v-if="store.pairingPending" class="pairing-card">
      <h2>{{ pairingTitle }}</h2>
      <template v-if="store.pairing?.mismatch">
        <p>“{{ store.pairing.mismatch.replacement_device_name }}”与此目录原先配对的手机不一致。仅在确认是自己的手机后继续使用原目录。</p>
        <p class="backup-path">{{ store.pairing.mismatch.selected_folder_path }}</p>
        <div class="backup-actions">
          <el-button type="primary" :disabled="store.busy" @click="store.decide(store.pairing.session_id, 'backup_in_new_folder')">备份到新目录</el-button>
          <el-button :disabled="store.busy" @click="store.decide(store.pairing.session_id, 'continue_in_selected_folder')">继续使用原目录</el-button>
          <el-button :disabled="store.busy" @click="store.decide(store.pairing.session_id, 'cancel')">取消此次配对</el-button>
        </div>
      </template>
      <p v-else-if="store.pairing?.state === 'pairing_mismatched'" role="status">请稍候，正在更新手机与备份目录的配对。</p>
      <template v-else-if="store.pairing">
        <div class="pairing-content">
          <img v-if="remaining > 0 && store.pairing.qr_image && store.pairing.state !== 'pairing_stopped'" class="pairing-qr" :src="store.pairing.qr_image" alt="AuBackup 手机备份配对二维码" />
          <el-empty v-else :description="store.pairing.state === 'pairing_stopped' ? '此次配对已取消，请关闭后重新开始' : '请刷新二维码后重新扫码'" />
          <div>
            <ol class="pairing-instructions">
              <li>在手机上打开 AuBackup，使用应用内的扫码功能。</li>
              <li>手机与电脑连接同一局域网，或使用 USB 数据线连接。</li>
              <li>完成配对后，在手机上选择相册并开始备份。</li>
            </ol>
            <p role="status" aria-live="polite">{{ remaining > 0 ? `二维码有效期 ${countdown}` : '二维码已过期' }}</p>
            <p class="backup-path">保存位置：{{ store.pairing.destination_parent }}</p>
          </div>
        </div>
        <div class="backup-actions">
          <el-button v-if="store.pairing.state !== 'pairing_stopped'" :loading="store.busy" @click="store.refreshQr(store.pairing.session_id)">刷新二维码</el-button>
          <el-button :disabled="store.busy" @click="cancelPairing">{{ store.pairing.state === 'pairing_stopped' ? '关闭配对' : '取消配对' }}</el-button>
        </div>
      </template>
    </el-card>

    <el-card v-else class="setup-card">
      <h2>开始备份</h2>
      <el-form label-position="top" @submit.prevent="startBackup()">
        <el-form-item label="备份到">
          <el-select v-model="selectedFolderId" aria-label="备份到" :empty-values="[null, undefined]" placeholder="选择备份设备" :disabled="!store.canStart">
            <el-option label="新手机备份" value="" />
            <el-option v-for="folder in store.folders" :key="folder.folder_id" :label="folder.device_name" :value="folder.folder_id" />
          </el-select>
        </el-form-item>
        <p v-if="selectedFolder" class="backup-path">继续备份到：{{ selectedFolder.folder_path }}</p>
        <el-form-item v-else label="电脑保存位置">
          <div class="destination-picker">
            <el-input v-model="destination" aria-label="电脑保存位置" :disabled="!store.canStart" placeholder="选择已有文件夹，手机照片将按设备保存到子目录" />
            <el-button :disabled="!store.canStart || !hasShellApi()" @click="chooseDestination">选择文件夹</el-button>
          </div>
        </el-form-item>
        <el-button type="primary" native-type="submit" :disabled="!store.canStart || (!selectedFolderId && !destination.trim())" :loading="store.busy">
          开始扫码备份
        </el-button>
        <p v-if="store.active" role="status">已有备份正在进行。请先完成或停止当前备份。</p>
      </el-form>
    </el-card>

    <el-card v-if="usbSupport?.is_windows || usbError" class="usb-card">
      <h2>iPhone / iPad USB 支持</h2>
      <p>{{ usbSupport?.is_ready ? 'USB 支持组件已就绪。' : '使用 USB 连接 iPhone / iPad 需要 Apple 手机支持组件；局域网和 Android 备份可继续使用。' }}</p>
      <p v-if="usbError" role="alert">{{ usbError }}</p>
      <ul v-if="usbSupport && !usbSupport.is_ready"><li v-for="component in usbSupport.missing_components" :key="component">{{ component }}</li></ul>
      <div class="backup-actions">
        <el-button v-if="usbSupport?.can_install && !usbSupport.is_ready" :loading="usbBusy" @click="installUsbSupport">安装 USB 支持</el-button>
        <el-button :loading="usbBusy" @click="loadUsbSupport">重新检查</el-button>
      </div>
    </el-card>

    <div class="backup-section-heading"><h2>已备份的手机</h2><span>{{ store.folders.length }} 台设备</span></div>
    <el-empty v-if="!store.folders.length" :description="store.loading ? '正在读取备份记录…' : '还没有手机备份。先选择保存位置，再用手机扫码。'" />
    <div v-else class="backup-devices">
      <el-card v-for="folder in store.folders" :key="folder.folder_id" class="device-card">
        <div class="backup-section-heading">
          <h3>{{ folder.device_name }}</h3>
          <el-tag :type="folder.status === 'completed' ? 'success' : folder.status === 'failed' ? 'danger' : 'info'">{{ statusLabel(folder.status) }}</el-tag>
        </div>
        <p>{{ folder.platform === 'ios' ? 'iPhone / iPad' : 'Android' }}</p>
        <p class="backup-path" :title="folder.folder_path">{{ folder.folder_path }}</p>
        <p>上次成功备份：{{ formatDate(folder.last_backup_at) }}</p>
        <template v-if="folder.status && folder.status !== 'paired'">
          <el-progress :percentage="progress(folder)" :status="folder.status === 'failed' ? 'exception' : folder.status === 'completed' ? 'success' : undefined" :show-text="false" />
          <p role="status">已保存 {{ folder.transferred_count }} / {{ folder.total_assets }} 项<span v-if="folder.failed_count">，失败 {{ folder.failed_count }} 项</span></p>
        </template>
        <p v-if="folder.status === 'paired'" role="status">配对完成，请在手机上选择相册并开始备份。</p>
        <div class="backup-actions">
          <el-button v-if="folder.status === 'paired' || folder.status === 'transferring'" type="danger" plain :disabled="store.busy" @click="stopBackup(folder)">停止备份</el-button>
          <el-button v-else type="primary" :disabled="!store.canStart" @click="startBackup(folder.folder_id)">再次备份</el-button>
          <el-button @click="router.push({ path: '/', query: { folder_id: folder.folder_id } })">浏览照片</el-button>
          <el-button :disabled="!hasShellApi() || !shellApi()?.open_folder" @click="openFolder(folder.folder_path)">打开目录</el-button>
        </div>
      </el-card>
    </div>
  </section>
</template>

<style scoped>
.backup-page { max-width: var(--dts-layout-settings-width); margin: 0 auto; padding: var(--dts-space-l); display: flex; flex-direction: column; gap: var(--dts-space-l); }
.backup-header, .backup-section-heading { display: flex; justify-content: space-between; align-items: center; gap: var(--dts-space-m); }
h1 { font-size: var(--dts-font-size-xl); margin: 0; }
h2, h3 { font-size: var(--dts-font-size-l); margin-block: 0 var(--dts-space-m); }
p, li { color: var(--dts-color-text-secondary); line-height: 1.6; }
.backup-section-heading h2, .backup-section-heading h3 { margin: 0; }
.backup-section-heading span { color: var(--dts-color-text-secondary); }
.destination-picker { display: flex; width: 100%; gap: var(--dts-space-s); }
.backup-path { overflow-wrap: anywhere; font-size: var(--dts-font-size-s); }
.backup-actions { display: flex; flex-wrap: wrap; gap: var(--dts-space-s); }
.backup-actions :deep(.el-button + .el-button) { margin-left: 0; }
.pairing-content { display: flex; flex-wrap: wrap; align-items: center; gap: var(--dts-space-l); }
.pairing-content > div { flex: 1; min-width: var(--dts-backup-qr-size); }
.pairing-qr { width: var(--dts-backup-qr-size); height: var(--dts-backup-qr-size); object-fit: contain; }
.pairing-instructions { padding-inline-start: var(--dts-space-l); }
.backup-devices { display: flex; flex-direction: column; gap: var(--dts-space-m); }
</style>

<script setup lang="ts">
// Settings/status page: model state + per-folder index status summary.
import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { showErrorToast } from '../composables/useErrorToast'
import { hasShellApi, shellApi } from '../shell/bridge'
import { useStatusStore } from '../stores/status'

const statusStore = useStatusStore()
const { snapshot: status, loading, modelDownload } = storeToRefs(statusStore)
const openingLogs = ref(false)
const canOpenLogs = computed(() => hasShellApi() && !!shellApi()?.open_logs_folder)

async function openLogsFolder(): Promise<void> {
  const nativeApi = shellApi()
  if (!nativeApi?.open_logs_folder || openingLogs.value) return
  openingLogs.value = true
  try {
    await nativeApi.open_logs_folder()
  } catch {
    showErrorToast('打开日志文件夹失败，请稍后重试。')
  } finally {
    openingLogs.value = false
  }
}

const MODEL_STATE_META: Record<string, { label: string; type: 'success' | 'warning' | 'danger' }> = {
  ready: { label: '就绪', type: 'success' },
  loading: { label: '加载中', type: 'warning' },
  failed: { label: '加载失败', type: 'danger' },
}

const modelBadge = computed(() => {
  const state = status.value?.model_state
  if (state === 'ready' || state === 'failed') return MODEL_STATE_META[state]
  if (modelDownload.value?.state === 'failed') {
    return { label: '下载失败', type: 'danger' as const }
  }
  if (modelDownload.value?.state === 'downloading') {
    return { label: '下载中', type: 'warning' as const }
  }
  return MODEL_STATE_META[state ?? ''] ?? { label: state ?? '未知', type: 'info' as const }
})

const downloading = computed(() => status.value?.model_state === 'loading' && modelDownload.value?.state === 'downloading')
const downloadPercent = computed(() => {
  const progress = modelDownload.value
  return progress?.total_bytes
    ? Math.min(100, Math.max(0, Math.round(progress.downloaded_bytes / progress.total_bytes * 100)))
    : 0
})

function formatBytes(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

onMounted(() => {
  void statusStore.refresh()
})
</script>

<template>
  <div class="settings-view" v-loading="loading" tabindex="-1" data-focus-region aria-label="设置与状态">
    <div class="settings-header">
      <h2>设置与状态</h2>
      <el-button data-command="refresh" @click="statusStore.refresh">刷新</el-button>
    </div>

    <template v-if="status">
      <section class="card">
        <h3>模型</h3>
        <el-tag :type="modelBadge.type" size="large">{{ modelBadge.label }}</el-tag>
        <div v-if="downloading && modelDownload" class="model-download" role="status" aria-live="polite">
          <p>正在下载模型</p>
          <el-progress
            :percentage="modelDownload.total_bytes ? downloadPercent : 50"
            :indeterminate="!modelDownload.total_bytes"
            :show-text="!!modelDownload.total_bytes"
            :aria-valuenow="modelDownload.total_bytes ? downloadPercent : undefined"
            :aria-valuetext="modelDownload.total_bytes ? undefined : '下载中，总大小未知'"
          />
          <p>
            已下载 {{ formatBytes(modelDownload.downloaded_bytes) }}
            <template v-if="modelDownload.total_bytes"> / {{ formatBytes(modelDownload.total_bytes) }}</template>
            <template v-else>，总大小未知</template>
          </p>
        </div>
        <p v-else-if="status.model_state === 'failed'">请重启应用重试，必要时检查模型缓存。</p>
        <p v-else-if="modelDownload?.state === 'failed' && status.model_state !== 'ready'">
          请检查网络连接后重启应用重试。
        </p>
        <p v-else-if="status.model_state === 'loading'">
          {{ modelDownload?.state === 'completed' ? '模型下载完成，正在加载…' : '正在初始化模型…' }}
        </p>
      </section>

      <section class="card">
        <h3>文件夹索引状态({{ status.folders.length }})</h3>
        <el-table v-if="status.folders.length" :data="status.folders" table-layout="auto">
          <el-table-column prop="path" label="路径" />
          <el-table-column prop="status" label="状态">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === 2 ? 'success' : row.status === 3 ? 'warning' : 'info'">
                {{ row.status === 2 ? '已索引' : row.status === 3 ? '部分失败' : row.status === 1 ? '索引中' : '扫描中' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="added_at" label="添加时间" />
        </el-table>
        <el-empty v-else description="还没有注册文件夹" />
      </section>
    </template>

    <section class="card">
      <h3>日志</h3>
      <el-button :disabled="!canOpenLogs" :loading="openingLogs" @click="openLogsFolder">
        打开日志文件夹
      </el-button>
      <p v-if="!canOpenLogs">请使用最新的桌面应用打开日志文件夹。</p>
    </section>
  </div>
</template>

<style scoped>
.settings-view {
  display: flex;
  flex-direction: column;
  gap: var(--dts-space-m);
  padding: var(--dts-space-m);
  max-width: var(--dts-layout-settings-width);
}

.settings-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.settings-header h2 {
  margin-block: 0;
}

.card {
  border: var(--dts-border-width) solid var(--dts-color-border);
  border-radius: var(--dts-radius-m);
  padding: var(--dts-space-m);
  background: var(--dts-color-bg-surface);
}

.model-download {
  margin-block-start: var(--dts-space-m);
  color: var(--dts-color-text-secondary);
}
</style>

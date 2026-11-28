<script setup lang="ts">
// Full-size image viewer with keyboard navigation within the list the user
// came from (search results or browse listing).
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { api } from '../api/client'
import { useViewerStore } from '../stores/viewer'
import { shellApi, hasShellApi } from '../shell/bridge'
import { hasOpenOverlay, isComposing, isEditable } from '../keyboard'

const route = useRoute()
const router = useRouter()
const viewer = useViewerStore()
const stage = ref<HTMLElement | null>(null)

const fileId = computed(() => String(route.params.fileId))
const currentItem = computed(() => viewer.current(fileId.value))
const prevId = computed(() => viewer.neighborOf(fileId.value, -1))
const nextId = computed(() => viewer.neighborOf(fileId.value, +1))

function reveal() {
  if (currentItem.value) {
    void shellApi()?.reveal(currentItem.value.path)
  }
}

function goTo(id: string | null) {
  if (id) void router.replace(`/viewer/${id}`)
}

function close() {
  void router.replace(viewer.sourcePath)
}

onBeforeRouteLeave((destination) => {
  if (destination.path === viewer.sourcePath) viewer.returnFocusId = fileId.value
})

function onKeydown(e: KeyboardEvent) {
  if (e.defaultPrevented || isComposing(e) || isEditable(e.target) || hasOpenOverlay()
    || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return
  if (e.key === 'ArrowLeft') {
    e.preventDefault()
    goTo(prevId.value)
  } else if (e.key === 'ArrowRight') {
    e.preventDefault()
    goTo(nextId.value)
  } else if (e.key === 'Escape' || (e.key === ' ' && e.target === stage.value)) {
    e.preventDefault()
    close()
  }
}

onMounted(() => {
  stage.value?.focus()
})
</script>

<template>
  <div class="viewer-view" @keydown="onKeydown">
    <div class="viewer-toolbar">
      <el-button data-command="close-viewer" @click="close">返回{{ viewer.sourcePath === '/search' ? '搜索结果' : '浏览' }}</el-button>
      <el-button :disabled="!prevId" @click="goTo(prevId)">← 上一张</el-button>
      <el-button :disabled="!nextId" @click="goTo(nextId)">下一张 →</el-button>
      <el-button v-if="hasShellApi()" data-command="reveal" link @click="reveal">
        在文件管理器中显示
      </el-button>
      <span class="viewer-path">{{ currentItem?.path ?? fileId }}</span>
    </div>
    <div ref="stage" class="viewer-stage" tabindex="0" data-focus-region aria-label="图片大图，左右切换，空格或 Escape 返回列表">
      <img class="viewer-image" :src="api.fileUrl(fileId)" :alt="fileId" />
    </div>
  </div>
</template>

<style scoped>
.viewer-view {
  display: flex;
  flex-direction: column;
  gap: var(--dts-space-s);
  height: calc(100vh - var(--dts-space-l));
  padding: var(--dts-space-m);
}

.viewer-toolbar {
  display: flex;
  align-items: center;
  gap: var(--dts-space-s);
  flex-wrap: wrap;
}

.viewer-path {
  color: var(--dts-color-text-muted);
  font-size: var(--dts-font-size-s);
}

.viewer-stage {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 0;
  border-radius: var(--dts-radius-m);
  background: var(--dts-color-bg-page);
}

.viewer-image {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
}
</style>

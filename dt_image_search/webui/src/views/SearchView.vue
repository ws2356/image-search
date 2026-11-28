<script setup lang="ts">
// Text-to-image search page: debounced query → merged per-folder CLIP results.
import { useSearchStore } from '../stores/search'
import { useViewerStore } from '../stores/viewer'
import { useRouter } from 'vue-router'
import ImageGrid from '../components/ImageGrid.vue'
import { computed, nextTick, onActivated, onMounted, ref, watch } from 'vue'
import { hasOpenOverlay, isComposing } from '../keyboard'

const store = useSearchStore()
const viewer = useViewerStore()
const router = useRouter()
const searchInput = ref<{ focus: () => void } | null>(null)
const resultsRegion = ref<HTMLElement | null>(null)
const grid = ref<InstanceType<typeof ImageGrid> | null>(null)
const hasResults = computed(() => !store.searching && !store.error && store.resultsQuery === store.query && store.results.length > 0 && !store.modelState)

async function restoreFocus() {
  const returnId = viewer.sourcePath === '/search' ? viewer.returnFocusId : null
  await nextTick()
  if (router.currentRoute.value.path !== '/search') return
  if (!returnId || !grid.value?.focus(returnId)) {
    searchInput.value?.focus()
  }
  if (returnId) viewer.returnFocusId = null
}

onMounted(restoreFocus)
onActivated(restoreFocus)

watch(hasResults, async (ready) => {
  if (!ready || document.activeElement !== resultsRegion.value) return
  await nextTick()
  grid.value?.focus()
})

function onKeydown(event: KeyboardEvent) {
  if (event.defaultPrevented || isComposing(event) || hasOpenOverlay()
    || event.ctrlKey || event.metaKey || event.altKey) return
  if (event.key === 'Escape') {
    event.preventDefault()
    void router.push('/')
  } else if (event.target instanceof HTMLInputElement) {
    if (event.key === 'Enter') {
      event.preventDefault()
      store.submitSearch()
    } else if (event.key === 'ArrowDown') {
      event.preventDefault()
      if (hasResults.value) grid.value?.focus()
      else resultsRegion.value?.focus()
    }
  }
}

function open(id: string) {
  viewer.setContext(store.results.map((r) => ({ id: r.id, path: r.path })), '/search')
  void router.push(`/viewer/${id}`)
}
</script>

<template>
  <div class="search-view" @keydown="onKeydown">
    <el-input
      ref="searchInput"
      class="search-input"
      data-search-input
      data-focus-region
      aria-label="搜索图片"
      v-model="store.query"
      placeholder="描述要找的图片,例如:海滩日落"
      clearable
      @input="store.runSearch"
    >
    </el-input>

    <section
      ref="resultsRegion"
      class="search-results"
      data-focus-region
      :tabindex="hasResults ? -1 : 0"
      :aria-busy="store.searching"
      aria-label="搜索结果"
    >
      <p v-if="store.searching" role="status">正在搜索…</p>
      <el-alert v-if="store.error" :title="store.error" type="error" :closable="false" />
      <el-alert
        v-if="store.modelState === 'loading'"
        class="state-alert"
        type="info"
        :closable="false"
        title="模型加载中"
        description="本地模型正在加载,搜索暂不可用,稍候再试。"
      />
      <el-alert
        v-else-if="store.modelState === 'failed'"
        class="state-alert"
        type="error"
        :closable="false"
        title="模型加载失败"
        description="本地模型加载失败,请重启应用或检查模型缓存。"
      />

      <ImageGrid v-else-if="hasResults" ref="grid" :items="store.results" show-score @open="open" />
      <el-empty v-else-if="!store.searching && !store.error" :description="store.query.trim() ? '没有找到匹配的图片，请调整描述' : '输入关键词在本地文件夹中搜索图片'" />
    </section>
  </div>
</template>

<style scoped>
.search-view {
  display: flex;
  flex-direction: column;
  gap: var(--dts-space-m);
  padding: var(--dts-space-m);
}

.search-input {
  max-width: var(--dts-layout-search-width);
  font-size: var(--dts-font-size-m);
}

.search-results:focus-visible {
  outline: var(--dts-border-width) solid var(--dts-color-primary);
  outline-offset: var(--dts-space-xs);
  border-radius: var(--dts-radius-s);
}
</style>

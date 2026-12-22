<script setup lang="ts">
// Thumbnail grid shared by search results and browse listings.
// Element Plus components are auto-imported; styles only use --dts-* tokens.
import { api } from '../api/client'
import { ref, watch } from 'vue'
import { isComposing } from '../keyboard'

export interface GridItem {
  id: string
  path: string
  score?: number
}

const props = withDefaults(defineProps<{ items: GridItem[]; showScore?: boolean }>(), { showScore: false })

const emit = defineEmits<{ open: [id: string] }>()
const grid = ref<HTMLElement | null>(null)
const activeId = ref<string | null>(null)

watch(() => props.items, (items) => {
  if (!items.some((item) => item.id === activeId.value)) activeId.value = items[0]?.id ?? null
}, { immediate: true })

function focus(id: string | null = activeId.value) {
  const buttons = [...grid.value?.querySelectorAll<HTMLButtonElement>('.grid-cell') ?? []]
  const button = buttons.find((element) => element.dataset.fileId === id) ?? buttons[0]
  if (!button) return false
  button.focus({ preventScroll: true })
  button.scrollIntoView?.({ block: 'nearest' })
  return true
}

defineExpose({ focus })

function onKeydown(event: KeyboardEvent, index: number) {
  if (isComposing(event) || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const columns = grid.value
    ? getComputedStyle(grid.value).gridTemplateColumns.split(' ').filter(Boolean).length || 1
    : 1
  const target = {
    ArrowLeft: index - 1,
    ArrowRight: index + 1,
    ArrowUp: index - columns,
    ArrowDown: index + columns,
    Home: 0,
    End: props.items.length - 1,
  }[event.key]
  if (target === undefined) return
  event.preventDefault()
  focus(props.items[Math.max(0, Math.min(target, props.items.length - 1))]?.id)
}

function open(id: string) {
  emit('open', id)
}
</script>

<template>
  <div ref="grid" class="image-grid" role="group" aria-label="图片列表，使用方向键选择图片">
    <button
      v-for="(item, index) in items"
      :key="item.id"
      class="grid-cell"
      type="button"
      :data-file-id="item.id"
      :tabindex="activeId === item.id ? 0 : -1"
      :aria-label="`${item.path.split(/[\\/]/).at(-1)}，第 ${index + 1} 张，共 ${items.length} 张`"
      @focus="activeId = item.id"
      @keydown="onKeydown($event, index)"
      @click="open(item.id)"
    >
      <el-image
        class="thumb"
        :src="api.thumbUrl(item.id)"
        fit="cover"
        lazy
      >
        <template #error>
          <div class="thumb-fallback">?</div>
        </template>
      </el-image>
      <el-tag v-if="showScore && item.score !== undefined" class="score-tag" size="small" type="info">
        {{ item.score.toFixed(3) }}
      </el-tag>
    </button>
  </div>
</template>

<style scoped>
.image-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, var(--dts-layout-thumbnail-min)), 1fr));
  gap: var(--dts-space-s);
}

.grid-cell {
  position: relative;
  border: none;
  padding: 0;
  background: none;
  cursor: pointer;
  border-radius: var(--dts-radius-m);
  overflow: hidden;
}

.grid-cell:focus-visible {
  outline: var(--dts-space-xs) solid var(--dts-color-primary);
  outline-offset: var(--dts-border-width);
}

.thumb {
  width: 100%;
  aspect-ratio: 1;
  display: block;
  background: var(--dts-color-bg-page);
}

.thumb-fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  color: var(--dts-color-text-muted);
  font-size: var(--dts-font-size-xl);
}

.score-tag {
  position: absolute;
  inset-block-end: var(--dts-space-xs);
  inset-inline-start: var(--dts-space-xs);
}
</style>

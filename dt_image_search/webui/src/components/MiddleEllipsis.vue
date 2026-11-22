<script setup lang="ts">
// Preserve both ends of directory names as the sidebar width changes.
// Author: Codex
// Created: 2026-11-22
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps<{ text: string }>()
const element = ref<HTMLElement | null>(null)
const visibleText = ref(props.text)
let observer: ResizeObserver | undefined
let context: CanvasRenderingContext2D | null = null

function fitText() {
  const target = element.value
  visibleText.value = props.text
  if (!target || !target.clientWidth) return
  context ??= document.createElement('canvas').getContext('2d')
  if (!context) return
  context.font = getComputedStyle(target).font
  const available = target.clientWidth
  if (context.measureText(props.text).width <= available) return

  const characters = Array.from(props.text)
  const shortened = (count: number) => {
    const start = characters.slice(0, Math.ceil(count / 2)).join('')
    const end = characters.slice(characters.length - Math.floor(count / 2)).join('')
    return `${start}…${end}`
  }
  let lower = 0
  let upper = characters.length - 1
  while (lower < upper) {
    const count = Math.ceil((lower + upper) / 2)
    if (context.measureText(shortened(count)).width <= available) lower = count
    else upper = count - 1
  }
  visibleText.value = shortened(lower)
}

onMounted(() => {
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(fitText)
    if (element.value) observer.observe(element.value)
  }
  fitText()
})

watch(() => props.text, fitText, { flush: 'post' })
onBeforeUnmount(() => observer?.disconnect())
</script>

<template>
  <span ref="element" class="middle-ellipsis" :aria-label="text">{{ visibleText }}</span>
</template>

<style scoped>
.middle-ellipsis {
  display: block;
  width: 100%;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
}
</style>

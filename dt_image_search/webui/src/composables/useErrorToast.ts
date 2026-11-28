// Keep user-facing errors transient without taking space from page content.
// Author: Codex (GPT-6)
// Created: 2026-11-28
import { watch, type WatchSource } from 'vue'
import { ElMessage } from 'element-plus'
import 'element-plus/es/components/message/style/css'

export function showErrorToast(message: string) {
  ElMessage.error({ message, grouping: true, showClose: true, duration: 5000 })
}

export function useErrorToast(source: WatchSource<string | null>) {
  watch(source, (message) => {
    if (message) showErrorToast(message)
  }, { immediate: true })
}

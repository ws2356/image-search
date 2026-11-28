// Shared server snapshot for search readiness, folder badges and settings.
// Author: Codex
// Created: 2026-11-13
import { computed, onScopeDispose, ref } from 'vue'
import { defineStore } from 'pinia'
import { api } from '../api/client'
import type { ModelDownloadStatus, StatusResponse } from '../api/types'
import { useFoldersStore } from './folders'

export const useStatusStore = defineStore('status', () => {
  const folders = useFoldersStore()
  const modelState = ref<string | null>(null)
  const modelDownload = ref<ModelDownloadStatus | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)
  let revision = 0
  let modelRevision = 0
  let downloadRevision = 0

  const snapshot = computed<StatusResponse | null>(() => modelState.value === null ? null : {
    model_state: modelState.value,
    model_download: modelDownload.value,
    folders: folders.folders,
  })

  async function refresh(): Promise<boolean> {
    const requestRevision = ++revision
    const previousModelRevision = modelRevision
    const previousDownloadRevision = downloadRevision
    loading.value = true
    error.value = null
    try {
      const response = await api.getStatus()
      if (requestRevision !== revision) return false
      if (previousModelRevision === modelRevision) modelState.value = response.model_state
      if (previousDownloadRevision === downloadRevision) modelDownload.value = response.model_download ?? null
      folders.folders = response.folders
      return true
    } catch {
      if (requestRevision === revision) error.value = '加载状态失败，请稍后重试'
      return false
    } finally {
      if (requestRevision === revision) loading.value = false
    }
  }

  function cancelRefresh() {
    revision += 1
    loading.value = false
  }

  function updateModelState(state: string) {
    modelRevision += 1
    modelState.value = state
  }

  function updateModelDownload(progress: ModelDownloadStatus) {
    downloadRevision += 1
    modelDownload.value = progress
  }

  onScopeDispose(cancelRefresh)

  return { modelState, modelDownload, snapshot, loading, error, refresh, cancelRefresh, updateModelState, updateModelDownload }
})

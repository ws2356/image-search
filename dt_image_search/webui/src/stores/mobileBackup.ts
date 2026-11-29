// Preserve backup progress and serialize commands across page navigation.
// Author: Codex
// Created: 2026-11-29
import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api, ApiError } from '../api/client'
import type { MobileBackupDecision, MobileBackupStatus } from '../api/types'

export const useMobileBackupStore = defineStore('mobileBackup', () => {
  const snapshot = ref<MobileBackupStatus | null>(null)
  const busy = ref(false)
  const loading = ref(false)
  const error = ref<string | null>(null)
  const folders = computed(() => snapshot.value?.folders ?? [])
  const pairing = computed(() => snapshot.value?.pairing ?? null)
  const active = computed(() => folders.value.find((folder) => ['paired', 'transferring'].includes(folder.status ?? '')))
  const pairingPending = computed(() => pairing.value !== null && pairing.value.state !== 'accepted')
  const canStart = computed(() => !busy.value && !active.value && !pairingPending.value)
  let revision = 0
  let refreshError: string | null = null

  function reportError(reason: unknown) {
    error.value = reason instanceof ApiError && typeof reason.detail === 'string'
      ? reason.detail
      : '手机备份操作失败，请检查连接后重试'
  }

  async function refresh() {
    if (busy.value || loading.value) return
    const requestRevision = ++revision
    loading.value = true
    try {
      const response = await api.getMobileBackup()
      if (requestRevision !== revision) return
      snapshot.value = response
      if (error.value === refreshError) error.value = null
      refreshError = null
    } catch (reason) {
      if (requestRevision === revision) {
        reportError(reason)
        refreshError = error.value
      }
    } finally {
      if (requestRevision === revision) loading.value = false
    }
  }

  async function command(action: () => Promise<MobileBackupStatus>) {
    if (busy.value) return
    revision += 1
    loading.value = false
    busy.value = true
    error.value = null
    refreshError = null
    try {
      snapshot.value = await action()
    } catch (reason) {
      reportError(reason)
    } finally {
      busy.value = false
    }
  }

  const start = (destination?: string, folderId?: string) => command(() => api.startMobileBackup(destination, folderId))
  const refreshQr = (sessionId: string) => command(() => api.refreshMobilePairing(sessionId))
  const cancel = (sessionId: string) => command(async () => {
    await api.cancelMobilePairing(sessionId)
    return api.getMobileBackup()
  })
  const decide = (sessionId: string, decision: MobileBackupDecision) => command(() => api.decideMobilePairing(sessionId, decision))
  const stop = (sessionId: string) => command(() => api.stopMobileBackup(sessionId))

  return { snapshot, folders, pairing, active, pairingPending, canStart, busy, loading, error, refresh, start, refreshQr, cancel, decide, stop }
})

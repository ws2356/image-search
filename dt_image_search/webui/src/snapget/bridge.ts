// Synchronize a native window snapshot without losing events during page loading.
// Author: Codex (GPT-5); Created: 2026-11-30
import { onMounted, onUnmounted, ref } from 'vue'

export interface ReceiveState {
  kind: 'receive'
  phase: string
  device_name: string
  payload_label: string
  error_message: string
  message: string
  download_progress: number
  pin_code: string
  text_content: string
  file_path: string
  image_count: number
  received_count: number
}

export interface SendState {
  kind: 'send'
  phase: 'waiting' | 'claimed' | 'expired'
  pc_name: string
  peer_device_name: string
  file_count: number
  filenames: string[]
  content_type: string
  address: string
  qr_image: string
}

export type SnapGetState = ReceiveState | SendState | { kind: 'idle' }
export type NativeAction = 'cancel' | 'dismiss' | 'copy_text' | 'reveal_file'

export interface SnapGetApi {
  get_state(): Promise<SnapGetState>
  cancel(): Promise<void>
  dismiss(): Promise<void>
  copy_text(): Promise<void>
  reveal_file(): Promise<void>
}

function nativeApi(): SnapGetApi | undefined {
  return (window as unknown as { pywebview?: { api?: SnapGetApi } }).pywebview?.api
}

export function useSnapGetState() {
  const state = ref<SnapGetState>({ kind: 'idle' })
  const error = ref('')
  const busy = ref(false)
  let disposed = false
  let polling = false
  let timer: ReturnType<typeof setTimeout> | undefined

  async function poll() {
    const api = nativeApi()
    if (disposed || polling || !api) return
    polling = true
    try {
      const next = await api.get_state()
      if (!disposed) state.value = next
    } catch (cause) {
      if (!disposed) error.value = String(cause)
    } finally {
      polling = false
      if (!disposed) timer = setTimeout(poll, 200)
    }
  }

  async function perform(action: NativeAction) {
    const api = nativeApi()
    if (!api || busy.value) return
    busy.value = true
    error.value = ''
    try {
      await api[action]()
    } catch (cause) {
      error.value = String(cause)
    } finally {
      busy.value = false
    }
  }

  function onReady() {
    if (timer !== undefined) clearTimeout(timer)
    void poll()
  }

  onMounted(() => {
    window.addEventListener('pywebviewready', onReady)
    onReady()
  })
  onUnmounted(() => {
    disposed = true
    if (timer !== undefined) clearTimeout(timer)
    window.removeEventListener('pywebviewready', onReady)
  })
  return { state, error, busy, perform }
}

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

export interface ShareSelection {
  label: string
  content_type: string
  file_count: number
  filenames: string[]
  text_preview: string
}

export interface HomeState {
  kind: 'home'
  ready: boolean
  pc_name: string
  selection: ShareSelection | null
}

export type SnapGetState = ReceiveState | SendState | HomeState | { kind: 'idle' }
export type NativeAction = 'cancel' | 'dismiss' | 'copy_text' | 'reveal_file'
  | 'choose_clipboard' | 'choose_files' | 'go_home'

export interface SnapGetApi {
  get_state(): Promise<SnapGetState>
  cancel(): Promise<void>
  dismiss(): Promise<void>
  copy_text(): Promise<void>
  reveal_file(): Promise<void>
  choose_clipboard(): Promise<void>
  choose_files(): Promise<void>
  confirm_share(): Promise<void>
  discard_selection(): Promise<void>
  go_home(): Promise<void>
}

function nativeApi(): SnapGetApi | undefined {
  const api = (window as unknown as { pywebview?: { api?: SnapGetApi } }).pywebview?.api
  return typeof api?.get_state === 'function' ? api : undefined
}

export function useSnapGetState() {
  const state = ref<SnapGetState>({ kind: 'home', ready: false, pc_name: '', selection: null })
  const error = ref('')
  const busy = ref(false)
  let disposed = false
  let polling = false
  let timer: ReturnType<typeof setTimeout> | undefined
  let revision = 0

  async function poll() {
    const api = nativeApi()
    if (disposed || polling || !api) return
    polling = true
    const requestedAt = revision
    try {
      const next = await api.get_state()
      if (!disposed && requestedAt === revision && !busy.value) state.value = next
    } catch (cause) {
      if (!disposed && requestedAt === revision && !busy.value) error.value = String(cause)
    } finally {
      polling = false
      if (!disposed) timer = setTimeout(poll, 200)
    }
  }

  async function perform(action: NativeAction) {
    const api = nativeApi()
    if (!api || busy.value) return
    revision += 1
    busy.value = true
    error.value = ''
    try {
      const choosingSource = action === 'choose_files' || action === 'choose_clipboard'
      if (choosingSource) {
        const previous = await api.get_state()
        if (previous.kind === 'home' && previous.selection) await api.discard_selection()
      }
      await api[action]()
      let next = await api.get_state()
      if (!disposed && choosingSource && next.kind === 'home' && next.selection) {
        await api.confirm_share()
        next = await api.get_state()
      }
      if (!disposed) state.value = next
    } catch (cause) {
      if (!disposed) error.value = String(cause)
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

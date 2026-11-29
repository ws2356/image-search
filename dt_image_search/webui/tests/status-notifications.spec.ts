// Verify transient errors and model progress across the real app shell and settings.
// Author: Codex (GPT-6)
// Created: 2026-11-28
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, disposePinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import App from '../src/App.vue'
import SettingsView from '../src/views/SettingsView.vue'
import SearchView from '../src/views/SearchView.vue'
import { useStatusStore } from '../src/stores/status'
import { useSearchStore } from '../src/stores/search'
import type { ModelDownloadStatus } from '../src/api/types'
import type { ShellApi } from '../src/shell/bridge'

vi.mock('../src/api/client', async (original) => {
  const module = await original<typeof import('../src/api/client')>()
  return { ...module, api: { ...module.api, getStatus: vi.fn(), search: vi.fn() } }
})

import { api } from '../src/api/client'

class FakeWebSocket {
  static current: FakeWebSocket
  onmessage: ((message: { data: string }) => void) | null = null
  constructor() { FakeWebSocket.current = this }
  close() {}
  receive(event: string, data: Record<string, unknown>) {
    this.onmessage?.({ data: JSON.stringify({ event, data }) })
  }
}

let wrapper: VueWrapper | undefined
let pinia: ReturnType<typeof createPinia>

async function render(path = '/') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div class="browse-content">浏览内容</div>' } },
      { path: '/settings', component: SettingsView },
      { path: '/search', component: SearchView },
      { path: '/backup', component: { template: '<div />' } },
    ],
  })
  await router.push(path)
  await router.isReady()
  wrapper = mount(App, { attachTo: document.body, global: { plugins: [pinia, router] } })
  await flushPromises()
  return { router, status: useStatusStore(), socket: FakeWebSocket.current }
}

function errorToasts() {
  return document.querySelectorAll('.el-message--error')
}

beforeEach(() => {
  vi.clearAllMocks()
  pinia = createPinia()
  setActivePinia(pinia)
  sessionStorage.setItem('dts-auth', 'tok')
  vi.stubGlobal('WebSocket', FakeWebSocket)
  vi.mocked(api.getStatus).mockResolvedValue({ model_state: 'ready', folders: [] })
})

afterEach(() => {
  ElMessage.closeAll()
  wrapper?.unmount()
  disposePinia(pinia)
  vi.unstubAllGlobals()
  delete window.pywebview
  window.dispatchEvent(new Event('pywebviewready'))
  sessionStorage.clear()
  document.body.innerHTML = ''
})

describe('settings log folder', () => {
  function logFolderButton() {
    return wrapper!.findAll('button').find((button) => button.text() === '打开日志文件夹')!
  }

  function injectNativeApi(openLogsFolder?: ShellApi['open_logs_folder']) {
    window.pywebview = {
      api: {
        pick_folder: vi.fn(),
        reveal: vi.fn(),
        open_folder: vi.fn(),
        open_logs_folder: openLogsFolder,
      },
    }
    window.dispatchEvent(new Event('pywebviewready'))
  }

  it('disables the native action in a browser', async () => {
    await render('/settings')
    expect(logFolderButton().attributes('disabled')).toBeDefined()
  })

  it('disables the action in a shell without log folder support', async () => {
    injectNativeApi()
    await render('/settings')
    expect(logFolderButton().attributes('disabled')).toBeDefined()
  })

  it('enables the action after native injection even when the status server is offline', async () => {
    vi.mocked(api.getStatus).mockRejectedValue(new Error('offline'))
    await render('/settings')
    const openLogsFolder = vi.fn().mockResolvedValue(undefined)
    injectNativeApi(openLogsFolder)
    await flushPromises()
    expect(logFolderButton().attributes('disabled')).toBeUndefined()
    await logFolderButton().trigger('click')
    await flushPromises()
    expect(openLogsFolder).toHaveBeenCalledOnce()
  })

  it('shows native failures in a toast and allows retrying', async () => {
    const openLogsFolder = vi.fn().mockRejectedValueOnce(new Error('permission denied'))
      .mockResolvedValue(undefined)
    injectNativeApi(openLogsFolder)
    await render('/settings')
    await logFolderButton().trigger('click')
    await flushPromises()
    expect(errorToasts()).toHaveLength(1)
    expect(errorToasts()[0].textContent).toContain('打开日志文件夹失败')
    expect(logFolderButton().attributes('disabled')).toBeUndefined()
    await logFolderButton().trigger('click')
    await flushPromises()
    expect(openLogsFolder).toHaveBeenCalledTimes(2)
  })
})

describe('status presentation', () => {
  it('leaves ordinary progress silent and shows errors in dismissible toasts', async () => {
    const { socket } = await render()
    socket.receive('status_message', { message: 'Indexing completed: /photos/' })
    await flushPromises()
    expect(wrapper!.text()).not.toContain('Indexing completed')
    expect(errorToasts()).toHaveLength(0)
    expect(wrapper!.find('.el-alert').exists()).toBe(false)

    socket.receive('status_message', { level: 'error', message: '无法读取图片' })
    await flushPromises()
    expect(errorToasts()).toHaveLength(1)
    expect(errorToasts()[0].textContent).toContain('无法读取图片')
    expect(errorToasts()[0].querySelector('.el-message__closeBtn')).not.toBeNull()
    expect(wrapper!.find('.browse-content').text()).toBe('浏览内容')

    socket.receive('status_message', { level: 'error', message: '无法读取图片' })
    await flushPromises()
    expect(errorToasts()).toHaveLength(1)
  })

  it('shows a model failure only once until the model recovers', async () => {
    const { socket } = await render()
    socket.receive('model_load_failed', {})
    await flushPromises()
    expect(errorToasts()).toHaveLength(1)
    expect(errorToasts()[0].textContent).toContain('模型加载失败')
    socket.receive('model_load_failed', {})
    await flushPromises()
    expect(errorToasts()).toHaveLength(1)
    expect(errorToasts()[0].querySelector('.el-badge')).toBeNull()
  })

  it('shows status refresh errors without inserting a banner', async () => {
    vi.mocked(api.getStatus).mockRejectedValue(new Error('offline'))
    await render('/settings')
    expect(errorToasts()).toHaveLength(1)
    expect(errorToasts()[0].textContent).toContain('加载状态失败')
    expect(wrapper!.find('.el-alert').exists()).toBe(false)
  })

  it('shows search failures as toasts while preserving the query', async () => {
    vi.mocked(api.search).mockRejectedValue(new Error('offline'))
    await render('/search')
    const search = useSearchStore()
    search.query = '海边'
    search.submitSearch()
    await flushPromises()
    expect(errorToasts()[0].textContent).toContain('搜索失败')
    expect(search.query).toBe('海边')
    expect(wrapper!.find('.el-alert').exists()).toBe(false)
  })

  it('restores download progress on entering settings and updates it live', async () => {
    const download: ModelDownloadStatus = { state: 'downloading', downloaded_bytes: 52428800, total_bytes: 104857600 }
    vi.mocked(api.getStatus).mockResolvedValue({
      model_state: 'loading', model_download: download, folders: [],
    })
    const { router, socket } = await render()
    expect(wrapper!.text()).not.toContain('正在下载模型')
    await router.push('/settings')
    await flushPromises()
    expect(wrapper!.text()).toContain('下载中')
    expect(wrapper!.text()).toMatch(/50\.0 MB\s*\/ 100\.0 MB/)
    expect(wrapper!.find('[role="progressbar"]').attributes('aria-valuenow')).toBe('50')

    socket.receive('model_download_progress', { ...download, downloaded_bytes: 78643200 })
    await flushPromises()
    expect(wrapper!.find('[role="progressbar"]').attributes('aria-valuenow')).toBe('75')
    socket.receive('model_download_progress', { ...download, state: 'completed', downloaded_bytes: 104857600 })
    await flushPromises()
    expect(wrapper!.text()).toContain('模型下载完成，正在加载')
    socket.receive('model_state_changed', { model_state: 'ready' })
    await flushPromises()
    expect(wrapper!.text()).toContain('就绪')
    expect(wrapper!.find('[role="progressbar"]').exists()).toBe(false)
    expect(errorToasts()).toHaveLength(0)
  })

  it('shows an indeterminate download when the server omits the total size', async () => {
    vi.mocked(api.getStatus).mockResolvedValue({
      model_state: 'loading',
      model_download: { state: 'downloading', downloaded_bytes: 1048576, total_bytes: null },
      folders: [],
    })
    await render('/settings')
    expect(wrapper!.text()).toContain('已下载 1.0 MB ，总大小未知')
    expect(wrapper!.find('.el-progress-bar__inner').classes()).toContain('el-progress-bar__inner--indeterminate')
    expect(wrapper!.find('[role="progressbar"]').attributes('aria-valuenow')).toBeUndefined()
  })

  it('retains a failed download in settings after the transient notification is gone', async () => {
    vi.mocked(api.getStatus).mockResolvedValue({
      model_state: 'loading',
      model_download: { state: 'failed', downloaded_bytes: 1048576, total_bytes: null },
      folders: [],
    })
    await render('/settings')
    expect(errorToasts()).toHaveLength(1)
    expect(errorToasts()[0].textContent).toContain('模型下载失败')
    ElMessage.closeAll()
    await flushPromises()
    expect(wrapper!.text()).toContain('下载失败')
    expect(wrapper!.text()).toContain('请检查网络连接后重启应用重试')
    expect(wrapper!.find('[role="progressbar"]').exists()).toBe(false)
  })

  it('shows a download failure once through live updates and later refreshes', async () => {
    const progress: ModelDownloadStatus = { state: 'failed', downloaded_bytes: 50, total_bytes: 100 }
    const { socket, status } = await render()
    socket.receive('model_download_progress', { ...progress })
    await flushPromises()
    expect(errorToasts()).toHaveLength(1)
    vi.mocked(api.getStatus).mockResolvedValue({
      model_state: 'loading', model_download: progress, folders: [],
    })
    await status.refresh()
    await flushPromises()
    expect(errorToasts()).toHaveLength(1)
    expect(errorToasts()[0].querySelector('.el-badge')).toBeNull()
  })

  it('replaces interrupted progress with the final model failure', async () => {
    vi.mocked(api.getStatus).mockResolvedValue({
      model_state: 'loading',
      model_download: { state: 'downloading', downloaded_bytes: 50, total_bytes: 100 },
      folders: [],
    })
    const { socket } = await render('/settings')
    socket.receive('model_load_failed', {})
    await flushPromises()
    expect(wrapper!.text()).toContain('加载失败')
    expect(wrapper!.text()).not.toContain('下载中')
    expect(wrapper!.find('[role="progressbar"]').exists()).toBe(false)
  })
})

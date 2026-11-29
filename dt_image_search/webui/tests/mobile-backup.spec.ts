// Verify backup decisions, state restoration and stale response handling.
// Author: Codex
// Created: 2026-11-29
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, disposePinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import MobileBackupView from '../src/views/MobileBackupView.vue'
import { useMobileBackupStore } from '../src/stores/mobileBackup'
import type { MobileBackupFolder, MobileBackupStatus, MobilePairing } from '../src/api/types'

vi.mock('../src/api/client', async (original) => {
  const module = await original<typeof import('../src/api/client')>()
  return {
    ...module,
    api: {
      ...module.api,
      getMobileBackup: vi.fn(), startMobileBackup: vi.fn(), refreshMobilePairing: vi.fn(),
      cancelMobilePairing: vi.fn(), decideMobilePairing: vi.fn(), stopMobileBackup: vi.fn(),
      getMobileUsbSupport: vi.fn(), installMobileUsbSupport: vi.fn(),
    },
  }
})

import { api, ApiError } from '../src/api/client'

const folder: MobileBackupFolder = {
  folder_id: '7', folder_path: '/backups/iPhone/', device_name: '我的 iPhone',
  platform: 'ios', transfer_state: 'transfer_completed', session_id: 'previous',
  status: 'completed', total_assets: 12, transferred_count: 12, failed_count: 0,
  updated_at: '2026-11-29T10:00:00Z', last_backup_at: '2026-11-29T10:00:00Z',
}
const pairing: MobilePairing = {
  session_id: 'pairing-one', destination_parent: '/backups', state: 'waiting',
  message: 'Waiting', device_name: null, folder_path: null, transport: null,
  qr_image: 'data:image/png;base64,cXJjb2Rl', expires_at: '2026-11-29T10:15:00Z',
  seconds_remaining: 900, mismatch: null,
}
let snapshot: MobileBackupStatus
let wrapper: VueWrapper | undefined
let pinia: ReturnType<typeof createPinia>
const confirmed = 'confirm' as Awaited<ReturnType<typeof ElMessageBox.confirm>>

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
  vi.setSystemTime(new Date('2026-11-29T10:00:00Z'))
  vi.resetAllMocks()
  snapshot = { destination_parent: '/backups', folders: [], pairing: null }
  pinia = createPinia()
  setActivePinia(pinia)
  vi.mocked(api.getMobileBackup).mockImplementation(async () => structuredClone(snapshot))
  vi.mocked(api.getMobileUsbSupport).mockResolvedValue({
    is_windows: false, is_ready: true, can_install: false, missing_components: [],
  })
})

afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  disposePinia(pinia)
  vi.restoreAllMocks()
  vi.useRealTimers()
  delete window.pywebview
  window.dispatchEvent(new Event('pywebviewready'))
})

async function render(path = '/backup') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/backup', component: MobileBackupView },
      { path: '/', component: { template: '<div>照片</div>' } },
    ],
  })
  await router.push(path)
  await router.isReady()
  wrapper = mount(MobileBackupView, { global: { plugins: [pinia, router] } })
  await flushPromises()
  return router
}

function button(label: string) {
  return wrapper!.findAll('button').find((item) => item.text().includes(label))!
}

describe('mobile backup page', () => {
  it('starts pairing using the selected parent and shows the shared QR', async () => {
    vi.mocked(api.startMobileBackup).mockResolvedValue({ ...snapshot, pairing })
    await render()
    expect(wrapper!.find('.el-select__placeholder').text()).toBe('新手机备份')
    expect(button('开始扫码备份').text()).toBe('开始扫码备份')
    await wrapper!.find('form').trigger('submit')
    await flushPromises()
    expect(api.startMobileBackup).toHaveBeenCalledWith('/backups', undefined)
    expect(wrapper!.find('img[alt="AuBackup 手机备份配对二维码"]').attributes('src')).toBe(pairing.qr_image)
    expect(wrapper!.text()).toContain('15:00')
    expect(wrapper!.text()).toContain('AuBackup')
  })

  it('restores a live pairing and cancels only after confirmation', async () => {
    snapshot.pairing = pairing
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel')
    await render()
    await button('取消配对').trigger('click')
    await flushPromises()
    expect(api.cancelMobilePairing).not.toHaveBeenCalled()
    confirm.mockResolvedValueOnce(confirmed)
    await button('取消配对').trigger('click')
    await flushPromises()
    expect(api.cancelMobilePairing).toHaveBeenCalledWith(pairing.session_id)
  })

  it('hides expired QR codes and refreshes the current session', async () => {
    snapshot.pairing = { ...pairing, expires_at: '2026-11-29T09:59:00Z', state: 'expired' }
    vi.mocked(api.refreshMobilePairing).mockResolvedValue({ ...snapshot, pairing })
    await render()
    expect(wrapper!.find('img.pairing-qr').exists()).toBe(false)
    expect(wrapper!.text()).toContain('二维码已过期')
    await button('刷新二维码').trigger('click')
    await flushPromises()
    expect(api.refreshMobilePairing).toHaveBeenCalledWith(pairing.session_id)
    expect(wrapper!.find('img.pairing-qr').exists()).toBe(true)
  })

  it('uses the selected device binding for backup again', async () => {
    snapshot.folders = [folder]
    vi.mocked(api.startMobileBackup).mockResolvedValue({ ...snapshot, pairing })
    await render('/backup?folder_id=7')
    await wrapper!.find('form').trigger('submit')
    await flushPromises()
    expect(api.startMobileBackup).toHaveBeenCalledWith(undefined, '7')
  })

  it('shows active transfer counts and stops it after confirmation', async () => {
    snapshot.folders = [{ ...folder, status: 'transferring', transferred_count: 4 }]
    vi.mocked(api.stopMobileBackup).mockResolvedValue({
      ...snapshot, folders: [{ ...folder, status: 'stopped_by_mobile' }],
    })
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue(confirmed)
    const router = await render()
    expect(wrapper!.text()).toContain('已保存 4 / 12 项')
    expect(button('开始扫码备份').attributes('disabled')).toBeDefined()
    await button('停止备份').trigger('click')
    await flushPromises()
    expect(api.stopMobileBackup).toHaveBeenCalledWith('previous')
    expect(wrapper!.text()).toContain('已停止')
    await button('浏览照片').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.folder_id).toBe('7')
  })

  it('requires an explicit choice before repairing a replacement phone binding', async () => {
    snapshot.pairing = {
      ...pairing, state: 'pairing_mismatched',
      mismatch: { selected_folder_path: folder.folder_path, replacement_device_name: '新 iPhone' },
    }
    vi.mocked(api.decideMobilePairing).mockResolvedValue(snapshot)
    await render()
    expect(api.decideMobilePairing).not.toHaveBeenCalled()
    expect(wrapper!.text()).toContain('新 iPhone')
    await button('继续使用原目录').trigger('click')
    expect(api.decideMobilePairing).toHaveBeenCalledWith(pairing.session_id, 'continue_in_selected_folder')
  })

  it('polls progress while mounted and stops polling when the page closes', async () => {
    await render()
    snapshot.folders = [{ ...folder, status: 'transferring', transferred_count: 3 }]
    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()
    expect(wrapper!.text()).toContain('已保存 3 / 12 项')
    wrapper!.unmount()
    wrapper = undefined
    const count = vi.mocked(api.getMobileBackup).mock.calls.length
    await vi.advanceTimersByTimeAsync(3000)
    expect(api.getMobileBackup).toHaveBeenCalledTimes(count)
  })

  it('keeps LAN backup available when Windows USB support needs installation', async () => {
    vi.mocked(api.getMobileUsbSupport).mockResolvedValue({
      is_windows: true, is_ready: false, can_install: true, missing_components: ['Apple USB driver'],
    })
    await render()
    expect(wrapper!.text()).toContain('Apple USB driver')
    expect(button('开始扫码备份').attributes('disabled')).toBeUndefined()
    expect(button('安装 USB 支持').exists()).toBe(true)
  })

  it('explains when the installed desktop backend does not support backup', async () => {
    const detail = '当前桌面端未提供手机备份接口，请更新并重启 AuSearch。'
    vi.mocked(api.getMobileBackup).mockRejectedValue(new ApiError(200, detail))
    vi.mocked(api.getMobileUsbSupport).mockRejectedValue(new ApiError(200, detail))
    await render()
    expect(useMobileBackupStore().error).toBe(detail)
    expect(wrapper!.find('.usb-card').text()).toContain(detail)
    expect(wrapper!.text()).not.toContain('请检查连接后重试')
  })
})

describe('mobile backup store', () => {
  it('ignores an earlier polling response once a pairing command has completed', async () => {
    let resolvePoll!: (value: MobileBackupStatus) => void
    vi.mocked(api.getMobileBackup).mockReturnValue(new Promise((resolve) => { resolvePoll = resolve }))
    vi.mocked(api.startMobileBackup).mockResolvedValue({ ...snapshot, pairing })
    const store = useMobileBackupStore()
    const pending = store.refresh()
    await store.start('/backups')
    resolvePoll(snapshot)
    await pending
    expect(store.pairing?.session_id).toBe(pairing.session_id)
    expect(store.loading).toBe(false)
  })

  it('reports backend conflicts and prevents concurrent commands', async () => {
    let rejectStart!: (reason: unknown) => void
    vi.mocked(api.startMobileBackup).mockReturnValue(new Promise((_, reject) => { rejectStart = reject }))
    const store = useMobileBackupStore()
    const pending = store.start('/backups')
    await store.start('/another')
    expect(api.startMobileBackup).toHaveBeenCalledTimes(1)
    rejectStart(new ApiError(409, '已有备份正在进行'))
    await pending
    expect(store.error).toBe('已有备份正在进行')
    expect(store.busy).toBe(false)
    await store.refresh()
    expect(store.error).toBe('已有备份正在进行')
  })
})

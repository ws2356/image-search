// Exercise lazy directory navigation with the real tree and folder store.
// Author: Codex
// Created: 2026-11-16
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import FolderTree from '../src/components/FolderTree.vue'
import { useFoldersStore } from '../src/stores/folders'
import type { FolderDto } from '../src/api/types'
import { ElMessage } from 'element-plus'

vi.mock('../src/api/client', () => ({
  api: { browse: vi.fn(), deleteFolder: vi.fn(), listFolders: vi.fn() },
}))

vi.mock('../src/shell/bridge', () => ({
  hasShellApi: vi.fn(),
  shellApi: vi.fn(),
}))

import { api } from '../src/api/client'
import { hasShellApi, shellApi, type ShellApi } from '../src/shell/bridge'

const PHOTOS: FolderDto = {
  id: '1', path: '/photos/', status: 2, added_at: 'x', updated_at: '2026-11-22 01:00:00',
}
const WORK: FolderDto = { id: '2', path: '/work/', status: 1, added_at: 'x' }
let wrapper: VueWrapper
let activeMenu: HTMLElement | null = null
const nativeApi: ShellApi = {
  pick_folder: vi.fn(),
  reveal: vi.fn(),
  open_folder: vi.fn().mockResolvedValue(undefined),
}

function row(path: string) {
  const result = wrapper.findAll('.el-tree-node__content')
    .find((content) => content.find('.folder-path').attributes('title') === path)
  if (!result) throw new Error(`Missing directory row: ${path}`)
  return result
}

function renderTree() {
  const pinia = createPinia()
  setActivePinia(pinia)
  useFoldersStore().folders = [PHOTOS, WORK]
  wrapper = mount(FolderTree, { attachTo: document.body, global: { plugins: [pinia] } })
}

async function contextMenu(path: string) {
  const trigger = row(path).find('.root-folder-node')
  await trigger.trigger('contextmenu')
  await flushPromises()
  activeMenu = document.querySelector(`[role="menu"][aria-labelledby="${trigger.attributes('id')}"]`)
  expect(activeMenu).not.toBeNull()
}

function menuAction(label: string): HTMLElement {
  const action = [...activeMenu!.querySelectorAll<HTMLElement>('[role="menuitem"]')]
    .find((item) => item.textContent?.trim() === label)
  if (!action) throw new Error(`Missing menu action: ${label}`)
  return action
}

describe('FolderTree directories', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(hasShellApi).mockReturnValue(true)
    vi.mocked(shellApi).mockReturnValue(nativeApi)
    vi.mocked(api.deleteFolder).mockResolvedValue(undefined)
    vi.mocked(api.listFolders).mockResolvedValue({ folders: [WORK] })
    vi.mocked(api.browse).mockImplementation(async (id, path) => ({
      folder: id === PHOTOS.id ? PHOTOS : WORK,
      subfolders: path === '/photos/'
        ? [{ ...PHOTOS, path: '/photos/2026/' }, { ...PHOTOS, path: '/photos/empty/' }]
        : path === '/photos/2026/' ? [{ ...PHOTOS, path: '/photos/2026/trip/' }] : [],
      files: [],
    }))
  })

  afterEach(() => {
    ElMessage.closeAll()
    wrapper?.unmount()
    document.body.innerHTML = ''
  })

  it('shows independent registered roots without recursively scanning them', () => {
    renderTree()
    expect(wrapper.findAll('.folder-path').map((label) => label.text())).toEqual(['photos', 'work'])
    expect(api.browse).not.toHaveBeenCalled()
  })

  it('shows status and the actual update time below the name without inline actions', () => {
    renderTree()
    expect(row('/photos/').find('.root-folder-name').text()).toBe('photos')
    expect(row('/photos/').find('.folder-meta').text()).toContain('已索引')
    expect(row('/photos/').find('.folder-updated').text()).toContain('2026/11/22')
    expect(row('/work/').find('.folder-updated').text()).toBe('暂无更新记录')
    expect(wrapper.text()).not.toContain('移除')
  })

  it('opens the right-clicked folder without selecting or expanding it', async () => {
    renderTree()
    await contextMenu('/work/')
    menuAction('在文件管理器中打开').click()
    await flushPromises()
    expect(nativeApi.open_folder).toHaveBeenCalledWith('/work/')
    expect(wrapper.emitted('select')).toBeUndefined()
    expect(api.browse).not.toHaveBeenCalled()
  })

  it('disables opening in the file manager without a native bridge', async () => {
    vi.mocked(hasShellApi).mockReturnValue(false)
    vi.mocked(shellApi).mockReturnValue(null)
    renderTree()
    await contextMenu('/photos/')
    expect(menuAction('在文件管理器中打开').getAttribute('aria-disabled')).toBe('true')
  })

  it('removes only the right-clicked registered folder after confirmation', async () => {
    renderTree()
    await contextMenu('/photos/')
    menuAction('移除文件夹').click()
    await flushPromises()
    expect(api.deleteFolder).not.toHaveBeenCalled()
    const confirm = [...document.querySelectorAll<HTMLButtonElement>('.el-message-box button')]
      .find((button) => button.textContent?.trim() === '移除')
    expect(confirm).toBeDefined()
    confirm!.click()
    await flushPromises()
    expect(api.deleteFolder).toHaveBeenCalledExactlyOnceWith('1')
    expect(wrapper.emitted('changed')).toEqual([[]])
  })

  it('keeps the folder when removal is cancelled', async () => {
    renderTree()
    await contextMenu('/photos/')
    menuAction('移除文件夹').click()
    await flushPromises()
    const cancel = [...document.querySelectorAll<HTMLButtonElement>('.el-message-box button')]
      .find((button) => button.textContent?.trim() === '取消')
    expect(cancel).toBeDefined()
    cancel!.click()
    await flushPromises()
    expect(api.deleteFolder).not.toHaveBeenCalled()
    expect(wrapper.emitted('changed')).toBeUndefined()
  })

  it('expands successive directory levels with root ownership and distinct path keys', async () => {
    renderTree()
    await row('/photos/').trigger('click')
    await flushPromises()
    expect(row('/photos/2026/').text()).toBe('2026')
    expect(row('/photos/empty/').text()).toBe('empty')
    expect(api.browse).toHaveBeenCalledTimes(1)

    await row('/photos/2026/').trigger('click')
    await flushPromises()
    expect(api.browse).toHaveBeenLastCalledWith('1', '/photos/2026/')
    expect(row('/photos/2026/trip/').exists()).toBe(true)
    expect(wrapper.emitted('select')?.at(-1)).toEqual([PHOTOS, '/photos/2026/'])
    expect(row('/work/').exists()).toBe(true)
    expect(wrapper.findAll('.delete-btn')).toHaveLength(0)
    expect(wrapper.findAll('.el-tag')).toHaveLength(2)
  })

  it('keeps empty directories selectable and collapses without fetching again', async () => {
    renderTree()
    await row('/photos/').trigger('click')
    await flushPromises()
    await row('/photos/empty/').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('select')?.at(-1)).toEqual([PHOTOS, '/photos/empty/'])
    const calls = vi.mocked(api.browse).mock.calls.length
    await row('/photos/').trigger('click')
    await row('/photos/').trigger('click')
    await flushPromises()
    expect(api.browse).toHaveBeenCalledTimes(calls)
  })

  it('allows a failed directory load to be retried', async () => {
    vi.mocked(api.browse).mockRejectedValueOnce(new Error('offline'))
    renderTree()
    await row('/photos/').trigger('click')
    await flushPromises()
    expect(document.querySelector('.el-message--error')?.textContent).toContain('无法读取 /photos/')
    expect(wrapper.find('.el-alert').exists()).toBe(false)
    await row('/photos/').trigger('click')
    await flushPromises()
    expect(row('/photos/2026/').exists()).toBe(true)
    expect(wrapper.find('.el-alert').exists()).toBe(false)
  })

  it('reloads expanded branches on refresh and shows newly created directories', async () => {
    renderTree()
    await row('/photos/').trigger('click')
    await flushPromises()
    vi.mocked(api.browse).mockResolvedValue({
      folder: PHOTOS, subfolders: [{ ...PHOTOS, path: '/photos/new/' }], files: [],
    })
    wrapper.vm.$.exposed!.refresh()
    await flushPromises()
    expect(row('/photos/new/').exists()).toBe(true)
    expect(wrapper.findAll('.folder-path').some((label) => label.text() === '2026')).toBe(false)
  })

  it('retains keyboard-expanded branches and tree focus across refresh', async () => {
    renderTree()
    const root = wrapper.find<HTMLElement>('[role="treeitem"]')
    root.element.focus()
    await root.trigger('keydown', { key: 'ArrowRight' })
    await flushPromises()
    expect(root.attributes('aria-expanded')).toBe('true')
    expect(wrapper.findAll('[role="treeitem"][tabindex="0"]')).toHaveLength(1)
    wrapper.vm.$.exposed!.refresh()
    await flushPromises()
    const refreshed = wrapper.find<HTMLElement>('[role="treeitem"]')
    expect(refreshed.attributes('aria-expanded')).toBe('true')
    expect(document.activeElement).toBe(refreshed.element)
    expect(row('/photos/2026/').exists()).toBe(true)
  })

  it('keeps a keyboard-collapsed branch closed after refresh', async () => {
    renderTree()
    const root = wrapper.find<HTMLElement>('[role="treeitem"]')
    root.element.focus()
    await root.trigger('keydown', { key: 'ArrowRight' })
    await flushPromises()
    await root.trigger('keydown', { key: 'ArrowLeft' })
    wrapper.vm.$.exposed!.refresh()
    await flushPromises()
    expect(wrapper.find('[role="treeitem"]').attributes('aria-expanded')).toBe('false')
  })

  it('reveals and highlights a directory selected through breadcrumbs or browse buttons', async () => {
    renderTree()
    await wrapper.setProps({ selectedFolderId: '1', selectedPath: '/photos/2026/trip/' })
    await flushPromises()
    expect(row('/photos/2026/trip/').element.parentElement?.classList.contains('is-current')).toBe(true)
    expect(api.browse).toHaveBeenCalledWith('1', '/photos/2026/')
  })

  it('updates roots when a folder is registered or removed', async () => {
    renderTree()
    useFoldersStore().folders = [WORK, { ...PHOTOS, id: '3', path: '/archive/' }]
    await flushPromises()
    expect(wrapper.findAll('.folder-path').map((label) => label.text())).toEqual(['work', 'archive'])
  })
})

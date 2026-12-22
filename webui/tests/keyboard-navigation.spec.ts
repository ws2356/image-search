// Exercise keyboard journeys through the real routes and shared UI components.
// Author: Codex (GPT-6)
// Created: 2026-11-28
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import App from '../src/App.vue'
import BrowseView from '../src/views/BrowseView.vue'
import SearchView from '../src/views/SearchView.vue'
import ViewerView from '../src/views/ViewerView.vue'
import SettingsView from '../src/views/SettingsView.vue'
import FolderTree from '../src/components/FolderTree.vue'
import { useSearchStore } from '../src/stores/search'
import { useStatusStore } from '../src/stores/status'
import { isMac } from '../src/keyboard'

vi.mock('../src/api/client', async (original) => {
  const module = await original<typeof import('../src/api/client')>()
  return {
    ...module,
    api: {
      ...module.api,
      listFolders: vi.fn(),
      browse: vi.fn(),
      search: vi.fn(),
      getStatus: vi.fn(),
    },
  }
})

vi.mock('../src/shell/bridge', () => ({
  hasShellApi: vi.fn(() => false),
  shellApi: vi.fn(() => null),
  pickFolder: vi.fn(),
}))

import { api } from '../src/api/client'
import { hasShellApi } from '../src/shell/bridge'

const folder = { id: '1', path: '/photos/', status: 2, added_at: 'x' }
const files = ['a', 'b', 'c'].map((name, index) => ({
  id: String(index + 1), path: `/photos/${name}.jpg`, folder_id: '1', status: 1, score: 0.9,
}))
let wrapper: VueWrapper | undefined

function press(key: string, options: KeyboardEventInit = {}, target: EventTarget = document.activeElement!) {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...options })
  target.dispatchEvent(event)
  return event
}

async function render(path = '/search', transitions = false) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: BrowseView },
      { path: '/search', component: SearchView },
      { path: '/settings', component: SettingsView },
      { path: '/backup', component: { template: '<div />' } },
      { path: '/viewer/:fileId', component: ViewerView },
    ],
  })
  await router.push(path)
  await router.isReady()
  const pinia = createPinia()
  setActivePinia(pinia)
  useStatusStore().modelState = 'ready'
  wrapper = mount(App, {
    attachTo: document.body,
    global: { plugins: [router, pinia], stubs: { transition: !transitions } },
  })
  await flushPromises()
  return { router, search: useSearchStore(), wrapper }
}

async function searchForResults() {
  const context = await render()
  context.search.query = 'beach'
  context.search.submitSearch()
  await flushPromises()
  return context
}

beforeEach(() => {
  vi.clearAllMocks()
  sessionStorage.clear()
  vi.mocked(hasShellApi).mockReturnValue(false)
  vi.mocked(api.listFolders).mockResolvedValue({ folders: [folder] })
  vi.mocked(api.browse).mockResolvedValue({ folder, subfolders: [], files })
  vi.mocked(api.getStatus).mockResolvedValue({ model_state: 'ready', folders: [folder] })
  vi.mocked(api.search).mockResolvedValue({ results: files })
})

afterEach(() => {
  wrapper?.unmount()
  document.body.innerHTML = ''
})

describe('keyboard navigation', () => {
  it('uses ordinary links for all main pages and focuses the search input', async () => {
    const { wrapper } = await render()
    expect(wrapper.findAll('.app-nav a').map((link) => link.attributes('href'))).toEqual(['/', '/search', '/backup', '/settings'])
    expect(document.activeElement).toBe(wrapper.find('input').element)
    expect(wrapper.findAll('.grid-cell')).toHaveLength(0)
    expect(wrapper.find('.search-results').attributes('tabindex')).toBe('0')
  })

  it('opens results as one Tab stop and moves between images with arrows', async () => {
    const { wrapper } = await searchForResults()
    const buttons = wrapper.findAll<HTMLButtonElement>('.grid-cell')
    expect(buttons.map((button) => button.element.tabIndex)).toEqual([0, -1, -1])
    buttons[0].element.focus()
    press('ArrowRight')
    await flushPromises()
    expect(document.activeElement).toBe(buttons[1].element)
    expect(buttons.map((button) => button.element.tabIndex)).toEqual([-1, 0, -1])
    press('End')
    expect(document.activeElement).toBe(buttons[2].element)
    press('Home')
    expect(document.activeElement).toBe(buttons[0].element)
  })

  it('transfers focus when results arrive only if the user entered the results region', async () => {
    let finish!: (value: { results: typeof files }) => void
    vi.mocked(api.search).mockReturnValue(new Promise((resolve) => { finish = resolve }))
    const { wrapper, search } = await render()
    search.query = 'beach'
    press('Enter')
    await flushPromises()
    const region = wrapper.find<HTMLElement>('.search-results')
    region.element.focus()
    finish({ results: files })
    await flushPromises()
    expect(document.activeElement).toBe(wrapper.find('.grid-cell').element)
  })

  it('does not steal focus from the input when live results arrive', async () => {
    const { wrapper, search } = await render()
    search.query = 'beach'
    press('Enter')
    await flushPromises()
    expect(api.search).toHaveBeenCalledWith('beach')
    expect(document.activeElement).toBe(wrapper.find('input').element)
  })

  it('returns from search to the previous browse directory without clearing the query', async () => {
    const { wrapper, router, search } = await render('/')
    wrapper.findComponent(FolderTree).vm.$emit('select', folder, '/photos/trip/')
    await flushPromises()
    await router.push('/search')
    await flushPromises()
    search.query = 'beach'
    press('Escape')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/')
    expect(search.query).toBe('beach')
    expect(wrapper.findComponent(FolderTree).props('selectedPath')).toBe('/photos/trip/')
  })

  it('ignores Enter and Escape during input-method composition', async () => {
    const { router, search } = await render()
    search.query = '海边'
    press('Enter', { isComposing: true })
    press('Escape', { isComposing: true })
    await flushPromises()
    expect(api.search).not.toHaveBeenCalled()
    expect(router.currentRoute.value.path).toBe('/search')
  })

  it('returns from the viewer to the last viewed result with the source tab active', async () => {
    const { wrapper, router } = await searchForResults()
    await wrapper.findAll('.grid-cell')[0].trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/viewer/1')
    expect(wrapper.find('.app-nav-link.is-active').text()).toBe('搜索')
    press('ArrowRight')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/viewer/2')
    press('Escape')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/search')
    expect((document.activeElement as HTMLElement).dataset.fileId).toBe('2')
  })

  it('does not change image when a modified arrow key is used', async () => {
    const { wrapper, router } = await searchForResults()
    await wrapper.find('.grid-cell').trigger('click')
    await flushPromises()
    press('ArrowRight', { ctrlKey: true })
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/viewer/1')
  })

  it('restores image focus when returning with browser history', async () => {
    const { wrapper, router } = await searchForResults()
    await wrapper.find('.grid-cell').trigger('click')
    await flushPromises()
    press('ArrowRight')
    await flushPromises()
    router.back()
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/search')
    expect((document.activeElement as HTMLElement).dataset.fileId).toBe('2')
  })

  it('closes the viewer with Escape even when focus is in the header', async () => {
    const { wrapper, router } = await searchForResults()
    await wrapper.find('.grid-cell').trigger('click')
    await flushPromises()
    wrapper.find<HTMLElement>('.shortcuts-button').element.focus()
    press('Escape')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/search')
    expect((document.activeElement as HTMLElement).dataset.fileId).toBe('1')
  })

  it('keeps the focused image while refreshing the same browse directory', async () => {
    const { wrapper } = await render('/')
    wrapper.findComponent(FolderTree).vm.$emit('select', folder)
    await flushPromises()
    wrapper.findAll<HTMLElement>('.grid-cell')[1].element.focus()
    let finish!: (value: Awaited<ReturnType<typeof api.browse>>) => void
    vi.mocked(api.browse).mockReturnValue(new Promise((resolve) => { finish = resolve }))
    await wrapper.find('[data-command="refresh"]').trigger('click')
    expect((document.activeElement as HTMLElement).dataset.fileId).toBe('2')
    finish({ folder, subfolders: [], files })
    await flushPromises()
    expect((document.activeElement as HTMLElement).dataset.fileId).toBe('2')
  })

  it('opens a directory menu from its focused tree item', async () => {
    const { wrapper } = await render('/', true)
    wrapper.find<HTMLElement>('[role="treeitem"]').element.focus()
    press('F10', { shiftKey: true })
    await flushPromises()
    const menu = document.querySelector<HTMLElement>('[role="menu"]')
    expect(menu?.textContent).toContain('移除文件夹')
    await vi.waitFor(() => expect(document.activeElement?.closest('[role="menu"]')).toBe(menu))
  })

  it('lets Enter activate a directory reached by keyboard', async () => {
    const { wrapper } = await render('/')
    const node = wrapper.find<HTMLElement>('[role="treeitem"]')
    node.element.focus()
    press('Enter')
    await flushPromises()
    expect(api.browse).toHaveBeenCalledWith('1', '/photos/')
    expect(wrapper.findAll('.grid-cell')).toHaveLength(3)
  })

  it('selects the query with the search shortcut and leaves browser tab shortcuts alone', async () => {
    const { wrapper, router, search } = await render()
    search.query = 'beach'
    const modifier = isMac ? { metaKey: true } : { ctrlKey: true }
    press('f', modifier)
    await flushPromises()
    const input = wrapper.find<HTMLInputElement>('input').element
    expect(input.selectionStart).toBe(0)
    expect(input.selectionEnd).toBe(5)
    const tabShortcut = press('1', modifier)
    await flushPromises()
    expect(tabShortcut.defaultPrevented).toBe(false)
    expect(router.currentRoute.value.path).toBe('/search')
  })

  it('gives dialogs priority over search Escape and page shortcuts', async () => {
    const { wrapper, router } = await render()
    await wrapper.find('.shortcuts-button').trigger('click')
    await flushPromises()
    const dialog = document.querySelector<HTMLElement>('[role="dialog"]')!
    expect(dialog.textContent).toContain('搜索页返回浏览')
    dialog.focus()
    press('f', isMac ? { metaKey: true } : { ctrlKey: true })
    expect(document.activeElement?.closest('[role="dialog"]')).toBe(dialog)
    press('Escape')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/search')
  })
})

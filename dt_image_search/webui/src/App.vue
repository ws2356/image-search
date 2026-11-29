<script setup lang="ts">
// App shell: top navigation, transient errors and routed content.
// Live events connect once here.
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useEventsStore } from './stores/events'
import { useViewerStore } from './stores/viewer'
import { useStatusStore } from './stores/status'
import { showErrorToast, useErrorToast } from './composables/useErrorToast'
import ShortcutHint from './components/ShortcutHint.vue'
import { focusRegion, hasOpenOverlay, isComposing, isMac, isPrimaryKey, primaryShortcut } from './keyboard'
import { hasShellApi } from './shell/bridge'

const events = useEventsStore()
const status = useStatusStore()
const route = useRoute()
const router = useRouter()
const viewer = useViewerStore()
const activePage = computed(() => route.path.startsWith('/viewer/') ? viewer.sourcePath : route.path)
const showShortcuts = ref(false)

useErrorToast(() => status.error)
useErrorToast(() => status.modelDownload?.state === 'failed'
  ? '模型下载失败，请检查网络连接后重启应用重试'
  : null)
useErrorToast(() => status.modelState === 'failed'
  ? '模型加载失败，索引与搜索暂不可用。请在设置中检查模型状态并重启应用重试。'
  : null)
const stopErrorEvents = events.onEvent((event, data) => {
  if (event === 'status_message' && data.level === 'error' && data.message) {
    showErrorToast(String(data.message))
  }
})

async function goTo(path: string, selectSearch = false) {
  await router.push(path)
  await nextTick()
  if (path === '/search') {
    const input = document.querySelector<HTMLInputElement>('[data-search-input] input, input[data-search-input]')
    input?.focus()
    if (selectSearch) input?.select()
  } else {
    const region = document.querySelector<HTMLElement>('main [data-focus-region]')
    if (region) focusRegion(region)
  }
}

function clickCommand(command: string): boolean {
  const button = document.querySelector<HTMLButtonElement>(`main [data-command="${command}"]:not(:disabled)`)
  if (!button) return false
  button.click()
  return true
}

function onKeydown(event: KeyboardEvent) {
  if (event.defaultPrevented || event.repeat || isComposing(event) || hasOpenOverlay()) return
  if (event.key === 'F6' && !event.metaKey && !event.ctrlKey && !event.altKey) {
    const regions = [...document.querySelectorAll<HTMLElement>('[data-focus-region]')]
    if (!regions.length) return
    event.preventDefault()
    const index = regions.findIndex((region) => region.contains(document.activeElement))
    const next = index < 0
      ? (event.shiftKey ? regions.length - 1 : 0)
      : (index + (event.shiftKey ? -1 : 1) + regions.length) % regions.length
    focusRegion(regions[next])
    return
  }
  if (event.key === 'Escape' && !event.ctrlKey && !event.metaKey && !event.altKey) {
    if (route.path === '/search') {
      event.preventDefault()
      void goTo('/')
      return
    }
    if (route.path.startsWith('/viewer/') && clickCommand('close-viewer')) {
      event.preventDefault()
      return
    }
  }
  if (hasShellApi() && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
    if (event.key === 'F5' && !event.altKey && clickCommand('refresh')) {
      event.preventDefault()
      return
    }
    if (!isMac && event.altKey && ['ArrowLeft', 'ArrowRight'].includes(event.key)) {
      event.preventDefault()
      router.go(event.key === 'ArrowLeft' ? -1 : 1)
      return
    }
  }
  if (!isPrimaryKey(event) || event.altKey) return
  const key = event.key.toLowerCase()
  if (!event.shiftKey && key === 'f') {
    event.preventDefault()
    void goTo('/search', true)
  } else if (!event.shiftKey && key === '/') {
    event.preventDefault()
    showShortcuts.value = true
  } else if (hasShellApi()) {
    if (!event.shiftKey && ['1', '2', '3'].includes(key)) {
      event.preventDefault()
      void goTo(key === '1' ? '/' : key === '2' ? '/search' : '/settings')
    } else if (event.shiftKey && key === 'o') {
      event.preventDefault()
      void goTo('/').then(() => clickCommand('add-folder'))
    } else if (key === 'r' && clickCommand(event.shiftKey ? 'reveal' : 'refresh')) {
      event.preventDefault()
    } else if (!event.shiftKey && (key === '[' || key === ']')) {
      event.preventDefault()
      router.go(key === '[' ? -1 : 1)
    }
  }
}

onMounted(() => {
  events.connect()
  window.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  stopErrorEvents()
  events.disconnect()
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <div class="app-root">
    <el-header class="app-header">
      <div class="app-brand">
        <span class="app-mark" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <rect x="3" y="4" width="18" height="16" rx="3" />
            <circle cx="8" cy="9" r="1.5" />
            <path d="m4 17 5-5 4 4 3-3 5 5" />
          </svg>
        </span>
        <span class="app-title">AuSearch</span>
      </div>
      <nav class="app-nav" aria-label="主导航" data-focus-region>
        <RouterLink class="app-nav-link" :class="{ 'is-active': activePage === '/' }" :aria-current="activePage === '/' ? 'page' : undefined" to="/">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <rect x="3" y="3" width="7" height="7" rx="1.5" />
            <rect x="14" y="3" width="7" height="7" rx="1.5" />
            <rect x="3" y="14" width="7" height="7" rx="1.5" />
            <rect x="14" y="14" width="7" height="7" rx="1.5" />
          </svg>
          <span>浏览</span>
        </RouterLink>
        <RouterLink class="app-nav-link" :class="{ 'is-active': activePage === '/search' }" :aria-current="activePage === '/search' ? 'page' : undefined" :title="`搜索图片 ${primaryShortcut('F')}`" to="/search">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">
            <circle cx="10.5" cy="10.5" r="6.5" />
            <path d="m16 16 5 5" />
          </svg>
          <span>搜索</span>
        </RouterLink>
        <RouterLink class="app-nav-link" :class="{ 'is-active': activePage === '/backup' }" :aria-current="activePage === '/backup' ? 'page' : undefined" to="/backup">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <rect x="6" y="2" width="12" height="20" rx="2" />
            <path d="M10 18h4M12 6v8m-3-3 3 3 3-3" />
          </svg>
          <span>手机备份</span>
        </RouterLink>
        <RouterLink class="app-nav-link" :class="{ 'is-active': activePage === '/settings' }" :aria-current="activePage === '/settings' ? 'page' : undefined" to="/settings">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="m9 3-.6 2.3-2 .9-2.2-.6-2 3.4 1.6 1.7v2.6L2.2 15l2 3.4 2.2-.6 2 .9L9 21h4l.6-2.3 2-.9 2.2.6 2-3.4-1.6-1.7v-2.6L19.8 9l-2-3.4-2.2.6-2-.9L13 3Z" />
            <circle cx="11" cy="12" r="3" />
          </svg>
          <span>设置</span>
        </RouterLink>
      </nav>
      <el-button class="shortcuts-button" text @click="showShortcuts = true">
        快捷键 <ShortcutHint :keys="primaryShortcut('/')" />
      </el-button>
    </el-header>
    <el-container class="app-container">
      <el-main class="app-main">
        <router-view v-slot="{ Component }">
          <KeepAlive include="BrowseView,SearchView">
            <component :is="Component" />
          </KeepAlive>
        </router-view>
      </el-main>
    </el-container>
    <el-dialog v-model="showShortcuts" title="键盘导航与快捷键" width="var(--dts-layout-search-width)" :close-on-click-modal="false">
      <p>使用 Tab 移动到下一项，Shift Tab 返回上一项。图片列表只占一个 Tab 位置，进入后使用方向键选图。</p>
      <dl class="shortcut-list">
        <div><dt>搜索图片并选中查询</dt><dd><ShortcutHint :keys="primaryShortcut('F')" /></dd></div>
        <div><dt>立即搜索／进入结果</dt><dd><ShortcutHint keys="Enter" /> / <ShortcutHint keys="Tab / ↓" /></dd></div>
        <div><dt>搜索页返回浏览，保留查询</dt><dd><ShortcutHint keys="Esc" /></dd></div>
        <div><dt>切换主要区域</dt><dd><ShortcutHint keys="F6 / Shift F6" /></dd></div>
        <div><dt>选择图片／第一张／最后一张</dt><dd><ShortcutHint keys="↑ ↓ ← →" /> / <ShortcutHint keys="Home / End" /></dd></div>
        <div><dt>打开图片／从大图返回列表</dt><dd><ShortcutHint keys="Enter / Space" /> / <ShortcutHint keys="Esc" /></dd></div>
        <div><dt>目录上一级</dt><dd><ShortcutHint :keys="isMac ? '⌘ ↑' : 'Alt ↑'" /></dd></div>
        <div><dt>目录操作菜单</dt><dd><ShortcutHint keys="Shift F10" /></dd></div>
        <template v-if="hasShellApi()">
          <div><dt>浏览／搜索／设置</dt><dd><ShortcutHint :keys="primaryShortcut('1 / 2 / 3')" /></dd></div>
          <div><dt>添加文件夹</dt><dd><ShortcutHint :keys="primaryShortcut('Shift O')" /></dd></div>
          <div><dt>刷新当前内容</dt><dd><ShortcutHint :keys="isMac ? '⌘ R' : 'Ctrl R / F5'" /></dd></div>
          <div><dt>大图在文件管理器中显示</dt><dd><ShortcutHint :keys="primaryShortcut('Shift R')" /></dd></div>
          <div><dt>页面后退／前进</dt><dd><ShortcutHint :keys="isMac ? '⌘ [ / ]' : 'Alt ← / →'" /></dd></div>
        </template>
      </dl>
      <p>输入文字或使用中文输入法时，保留输入操作。弹窗打开时优先操作弹窗。Mac 的 F6 可能需要同时按 Fn。</p>
      <template #footer><el-button @click="showShortcuts = false">关闭 <ShortcutHint keys="Esc" /></el-button></template>
    </el-dialog>
  </div>
</template>

<style scoped>
.app-header {
  display: flex;
  align-items: center;
  gap: var(--dts-space-l);
  flex-wrap: wrap;
  border-block-end: var(--dts-border-width) solid var(--dts-color-border);
  background: var(--dts-color-bg-page);
  height: auto;
  min-height: var(--dts-layout-header-height);
  padding: var(--dts-space-s) var(--dts-space-l);
}

.app-main {
  padding: 0;
}

.app-brand {
  display: flex;
  align-items: center;
  gap: var(--dts-space-s);
  flex-shrink: 0;
}

.app-mark {
  display: flex;
  align-items: center;
  justify-content: center;
  width: var(--dts-space-xl);
  height: var(--dts-space-xl);
  border-radius: var(--dts-radius-m);
  color: var(--dts-color-primary-contrast);
  background: var(--dts-color-primary);
}

.app-mark svg {
  width: var(--dts-space-l);
  height: var(--dts-space-l);
}

.app-title {
  font-size: var(--dts-font-size-l);
  font-weight: var(--dts-font-weight-semibold);
  color: var(--dts-color-text-primary);
}

.app-nav {
  display: flex;
  align-items: center;
  gap: var(--dts-space-xs);
  height: auto;
  max-width: 100%;
  padding: var(--dts-space-xs);
  border-block-end: none;
  border-radius: var(--dts-radius-l);
  background: var(--dts-color-bg-navigation);
}

.app-nav-link {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--dts-space-s);
  height: var(--dts-layout-navigation-item-height);
  padding-inline: var(--dts-space-m);
  border-block-end: none;
  border-radius: var(--dts-radius-m);
  font-size: var(--dts-font-size-m);
  line-height: normal;
  color: var(--dts-color-text-secondary);
  text-decoration: none;
  transition: background-color var(--dts-transition-fast), color var(--dts-transition-fast),
    box-shadow var(--dts-transition-fast);
}

.app-nav-link:hover,
.app-nav-link:focus {
  color: var(--dts-color-text-primary);
  background: var(--dts-color-bg-navigation-hover);
}

.app-nav-link.is-active {
  border-block-end: none;
  color: var(--dts-color-primary);
  background: var(--dts-color-bg-surface);
  box-shadow: var(--dts-shadow-navigation);
  font-weight: var(--dts-font-weight-semibold);
}

.app-nav-link:focus-visible {
  outline: var(--dts-border-width) solid var(--dts-color-primary);
  outline-offset: var(--dts-border-width);
}

.nav-icon {
  width: var(--dts-space-m);
  height: var(--dts-space-m);
  flex-shrink: 0;
}

.shortcuts-button {
  margin-inline-start: auto;
}

.shortcut-list > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--dts-space-s);
  padding-block: var(--dts-space-s);
  border-block-end: var(--dts-border-width) solid var(--dts-color-border);
}

.shortcut-list dd {
  margin: 0;
}
</style>

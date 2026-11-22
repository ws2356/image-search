<script setup lang="ts">
// App shell: top navigation + global status banner + routed view.
// Live events connect once here.
import { computed, onMounted, onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import { useEventsStore } from './stores/events'
import StatusBanner from './components/StatusBanner.vue'

const events = useEventsStore()
const route = useRoute()
const activePage = computed(() => route.path.startsWith('/viewer/') ? '/' : route.path)

onMounted(() => {
  events.connect()
})

onUnmounted(events.disconnect)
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
      <el-menu class="app-nav" mode="horizontal" :default-active="activePage" :ellipsis="false" router aria-label="主导航">
        <el-menu-item index="/">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <rect x="3" y="3" width="7" height="7" rx="1.5" />
            <rect x="14" y="3" width="7" height="7" rx="1.5" />
            <rect x="3" y="14" width="7" height="7" rx="1.5" />
            <rect x="14" y="14" width="7" height="7" rx="1.5" />
          </svg>
          <span>浏览</span>
        </el-menu-item>
        <el-menu-item index="/search">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">
            <circle cx="10.5" cy="10.5" r="6.5" />
            <path d="m16 16 5 5" />
          </svg>
          <span>搜索</span>
        </el-menu-item>
        <el-menu-item index="/settings">
          <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="m9 3-.6 2.3-2 .9-2.2-.6-2 3.4 1.6 1.7v2.6L2.2 15l2 3.4 2.2-.6 2 .9L9 21h4l.6-2.3 2-.9 2.2.6 2-3.4-1.6-1.7v-2.6L19.8 9l-2-3.4-2.2.6-2-.9L13 3Z" />
            <circle cx="11" cy="12" r="3" />
          </svg>
          <span>设置</span>
        </el-menu-item>
      </el-menu>
    </el-header>
    <StatusBanner />
    <el-container class="app-container">
      <el-main>
        <router-view />
      </el-main>
    </el-container>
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

.app-nav :deep(.el-menu-item) {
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
  transition: background-color var(--dts-transition-fast), color var(--dts-transition-fast),
    box-shadow var(--dts-transition-fast);
}

.app-nav :deep(.el-menu-item:hover),
.app-nav :deep(.el-menu-item:focus) {
  color: var(--dts-color-text-primary);
  background: var(--dts-color-bg-navigation-hover);
}

.app-nav :deep(.el-menu-item.is-active) {
  border-block-end: none;
  color: var(--dts-color-primary);
  background: var(--dts-color-bg-surface);
  box-shadow: var(--dts-shadow-navigation);
  font-weight: var(--dts-font-weight-semibold);
}

.app-nav :deep(.el-menu-item:focus-visible) {
  outline: var(--dts-border-width) solid var(--dts-color-primary);
  outline-offset: var(--dts-border-width);
}

.nav-icon {
  width: var(--dts-space-m);
  height: var(--dts-space-m);
  flex-shrink: 0;
}
</style>

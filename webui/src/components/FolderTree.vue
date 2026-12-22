<script setup lang="ts">
// Lazy directory tree; status and removal belong only to registered roots.
import { nextTick, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { LoadFunction, TreeInstance, TreeNodeData } from 'element-plus'
import { useFoldersStore } from '../stores/folders'
import { useFolderTree, type DirectoryNode } from '../composables/useFolderTree'
import type { FolderDto } from '../api/types'
import { hasShellApi, shellApi } from '../shell/bridge'
import MiddleEllipsis from './MiddleEllipsis.vue'
import { isComposing } from '../keyboard'
import { useErrorToast } from '../composables/useErrorToast'

const props = defineProps<{ selectedFolderId?: string; selectedPath?: string }>()
const store = useFoldersStore()
const { roots, expandedKeys, currentKey, expand, collapse, children } = useFolderTree(
  () => store.folders,
  () => ({ folderId: props.selectedFolderId, path: props.selectedPath }),
)
let refreshRevision = 0
const loadError = ref<string | null>(null)
useErrorToast(loadError)
const tree = ref<TreeInstance>()

function onFocus(event: FocusEvent) {
  const target = event.target as HTMLElement
  if (target.getAttribute('role') !== 'treeitem') return
  tree.value?.$el.querySelectorAll('[role="treeitem"]').forEach((element: HTMLElement) => {
    element.tabIndex = element === target ? 0 : -1
  })
}

function onKeydown(event: KeyboardEvent) {
  if (isComposing(event)) return
  const target = event.target as HTMLElement
  if (target.getAttribute('role') !== 'treeitem') return
  const node = tree.value?.getNode(target.dataset.key!)
  if (!node) return
  if (event.key === 'ContextMenu' || (event.shiftKey && event.key === 'F10')) {
    const trigger = target.querySelector<HTMLElement>('.root-folder-node')
    if (!trigger) return
    event.preventDefault()
    event.stopPropagation()
    trigger.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true }))
    return
  }
  if (event.altKey || event.metaKey || event.ctrlKey || event.shiftKey) return
  if (!['Enter', ' ', 'ArrowLeft', 'ArrowRight'].includes(event.key)) return
  event.preventDefault()
  event.stopPropagation()
  const directory = node.data as DirectoryNode
  if (event.key === 'Enter' || event.key === ' ') {
    emit('select', directory.root, directory.path)
  } else if (event.key === 'ArrowRight') {
    if (!node.expanded) node.expand(() => expand(directory))
    else target.querySelector<HTMLElement>('[role="group"] [role="treeitem"]')?.focus()
  } else if (node.expanded) {
    node.collapse()
    collapse(directory)
  } else {
    target.parentElement?.closest<HTMLElement>('[role="treeitem"]')?.focus()
  }
}

const emit = defineEmits<{
  select: [folder: FolderDto, path: string]
  changed: []
}>()

const loadNode: LoadFunction = async (node, resolve, reject) => {
  if (node.level === 0) {
    resolve(roots.value)
    return
  }
  const directory = node.data as DirectoryNode
  const requestRevision = refreshRevision
  loadError.value = null
  try {
    const nodes = await children(directory)
    resolve(nodes)
    if (requestRevision === refreshRevision) loadError.value = null
  } catch {
    if (requestRevision === refreshRevision) loadError.value = `无法读取 ${directory.path}，请重试`
    reject()
  }
}

function reconcile(directories: DirectoryNode[], previous: DirectoryNode[], parent?: DirectoryNode) {
  const current = tree.value
  if (!current) return
  const keys = new Set(directories.map((directory) => directory.key))
  for (const directory of previous) {
    if (!keys.has(directory.key)) current.remove(directory)
  }
  let sibling: DirectoryNode | undefined
  for (const directory of [...directories].reverse()) {
    const existing = current.getNode(directory.key)
    if (existing) Object.assign(existing.data, directory)
    else if (sibling) current.insertBefore(directory, sibling.key)
    else current.append(directory, parent ?? current.root)
    sibling = directory
  }
}

watch(roots, (directories, previous) => reconcile(directories, previous), { flush: 'post' })

async function refresh() {
  const revision = ++refreshRevision
  const focused = document.activeElement as HTMLElement | null
  const hadFocus = tree.value?.$el.contains(focused)
  loadError.value = null
  const nodes = roots.value.map((directory) => tree.value?.getNode(directory.key))
    .filter((node) => node !== null && node !== undefined)
  const pending: Promise<void>[] = []
  for (const node of nodes) {
    if (!node.loaded) continue
    if (!node.expanded) {
      node.loaded = false
      node.updateLeafState()
      continue
    }
    nodes.push(...node.childNodes)
    const directory = node.data as DirectoryNode
    pending.push((async () => {
      try {
        const directories = await children(directory)
        if (revision !== refreshRevision || tree.value?.getNode(directory.key) !== node) return
        reconcile(directories, node.childNodes.map((child) => child.data as DirectoryNode), directory)
      } catch {
        if (revision === refreshRevision && tree.value?.getNode(directory.key) === node) {
          loadError.value = `无法读取 ${directory.path}，请重试`
        }
      }
    })())
  }
  await Promise.all(pending)
  await nextTick()
  if (revision === refreshRevision && hadFocus && !focused?.isConnected && document.activeElement === document.body) {
    const target = tree.value?.$el.querySelector('[role="treeitem"]') as HTMLElement | undefined
    target?.focus({ preventScroll: true })
  }
}

defineExpose({ refresh })

const STATUS_META: Record<number, { label: string; type: 'info' | 'primary' | 'success' | 'warning' }> = {
  0: { label: '扫描中', type: 'info' },
  1: { label: '索引中', type: 'primary' },
  2: { label: '已索引', type: 'success' },
  3: { label: '部分失败', type: 'warning' },
}

function badge(status: number) {
  return STATUS_META[status] ?? { label: `状态 ${status}`, type: 'info' as const }
}

async function onDelete(folder: FolderDto) {
  try {
    await ElMessageBox.confirm(`移除“${folder.path}”及其索引？原始文件会保留。`, '移除文件夹', {
      confirmButtonText: '移除',
      cancelButtonText: '取消',
      type: 'warning',
    })
  } catch {
    return
  }
  try {
    await store.remove(folder.id)
    emit('changed')
  } catch {
    ElMessage.error('移除文件夹失败，请重试')
  }
}

async function onCommand(command: string, folder: FolderDto) {
  if (command === 'remove') {
    await onDelete(folder)
  } else if (command === 'open') {
    try {
      await shellApi()?.open_folder(folder.path)
    } catch {
      ElMessage.error('无法打开文件夹，请确认目录仍存在')
    }
  }
}

function updatedTime(value?: string | null): string {
  if (!value) return '暂无更新记录'
  const date = new Date(/[zZ]$|[+-]\d{2}:?\d{2}$/.test(value) ? value : `${value.replace(' ', 'T')}Z`)
  if (Number.isNaN(date.getTime())) return '暂无更新记录'
  return `上次更新 ${date.toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hour12: false,
  })}`
}
</script>

<template>
  <el-tree
    ref="tree"
    class="folder-tree"
    data-focus-region
    node-key="key"
    :props="{ label: 'label', class: (data: TreeNodeData) => data.isRoot ? 'root-directory' : '' }"
    lazy
    :load="loadNode"
    :default-expanded-keys="expandedKeys"
    :current-node-key="currentKey"
    :auto-expand-parent="false"
    :expand-on-click-node="true"
    highlight-current
    @keydown.capture="onKeydown"
    @focusin="onFocus"
    @node-click="(data: DirectoryNode) => emit('select', data.root, data.path)"
    @node-expand="expand"
    @node-collapse="collapse"
  >
    <template #default="{ data }">
      <el-dropdown
        v-if="data.isRoot"
        class="folder-dropdown"
        trigger="contextmenu"
        :tabindex="-1"
        @command="(command: string) => onCommand(command, data.root)"
      >
        <span class="folder-node root-folder-node">
          <MiddleEllipsis class="folder-path root-folder-name" :text="data.label" :title="data.path" />
          <span class="folder-meta">
            <el-tag size="small" :type="badge(data.root.status).type">{{ badge(data.root.status).label }}</el-tag>
            <span class="folder-updated" :title="updatedTime(data.root.updated_at)">{{ updatedTime(data.root.updated_at) }}</span>
          </span>
        </span>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="open" :disabled="!hasShellApi() || !shellApi()?.open_folder">
              在文件管理器中打开
            </el-dropdown-item>
            <el-dropdown-item command="remove" divided class="remove-folder-action">移除文件夹</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
      <span v-else class="folder-node">
        <span class="folder-path" :title="data.path">{{ data.label }}</span>
      </span>
    </template>
  </el-tree>
</template>

<style scoped>
.folder-tree {
  background: transparent;
}

.folder-tree :deep(.root-directory > .el-tree-node__content) {
  height: auto;
  padding-block: var(--dts-space-s);
}

.folder-dropdown {
  display: flex;
  flex: 1;
  min-width: 0;
}

.folder-node {
  display: flex;
  align-items: center;
  gap: var(--dts-space-s);
  width: 100%;
  min-width: 0;
  padding-inline-end: var(--dts-space-s);
  box-sizing: border-box;
}

.folder-path {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--dts-font-size-s);
}

.root-folder-node {
  flex-direction: column;
  align-items: stretch;
  gap: var(--dts-space-xs);
}

.root-folder-name {
  flex: initial;
  color: var(--dts-color-text-primary);
  font-size: var(--dts-font-size-m);
  line-height: 1.5;
}

.folder-meta {
  display: flex;
  align-items: center;
  gap: var(--dts-space-s);
  min-width: 0;
  color: var(--dts-color-text-muted);
  font-size: var(--dts-font-size-xs);
}

.folder-meta :deep(.el-tag) {
  flex-shrink: 0;
  font-size: inherit;
}

.folder-updated {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.remove-folder-action {
  color: var(--dts-color-danger);
}
</style>

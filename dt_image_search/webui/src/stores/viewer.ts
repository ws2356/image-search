import { defineStore } from 'pinia'
import { ref } from 'vue'

export interface ViewerItem {
  id: string
  path: string
}

// Context for the image viewer: the items of the grid the user navigated
// from (search results or browse listing).
export const useViewerStore = defineStore('viewer', () => {
  const items = ref<ViewerItem[]>([])
  const sourcePath = ref('/')
  const returnFocusId = ref<string | null>(null)

  function setContext(newItems: ViewerItem[], source = '/') {
    items.value = newItems
    sourcePath.value = source
    returnFocusId.value = null
  }

  function current(id: string): ViewerItem | null {
    return items.value.find((item) => item.id === id) ?? null
  }

  function neighborOf(id: string, offset: number): string | null {
    const index = items.value.findIndex((item) => item.id === id)
    if (index === -1) return null
    const next = index + offset
    return next >= 0 && next < items.value.length ? items.value[next].id : null
  }

  return { items, sourcePath, returnFocusId, setContext, current, neighborOf }
})

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, ModelNotReady } from '../api/client'
import type { SearchResultDto } from '../api/types'
import { useStatusStore } from './status'

const DEBOUNCE_MS = 300

export const useSearchStore = defineStore('search', () => {
  const query = ref('')
  const results = ref<SearchResultDto[]>([])
  const searching = ref(false)
  const resultsQuery = ref('')
  const error = ref<string | null>(null)
  const status = useStatusStore()
  const modelState = computed(() => status.modelState === 'ready' ? null : status.modelState)

  let timer: ReturnType<typeof setTimeout> | null = null
  let seq = 0
  let activeQuery: string | null = null

  async function _execute(q: string, my: number) {
    activeQuery = q
    try {
      const resp = await api.search(q)
      if (my !== seq) return // superseded by a newer query
      results.value = resp.results
      resultsQuery.value = q
      status.updateModelState('ready')
    } catch (e) {
      if (my !== seq) return
      if (e instanceof ModelNotReady) {
        // Show a hint, not a fake "no results" page.
        status.updateModelState(e.modelState)
      } else {
        error.value = '搜索失败，请重试'
      }
    } finally {
      if (my === seq) {
        searching.value = false
        activeQuery = null
      }
    }
  }

  function scheduleSearch(q: string, immediate: boolean) {
    if (immediate && !timer && searching.value && activeQuery === q) return
    query.value = q
    if (timer) clearTimeout(timer)
    timer = null
    const revision = ++seq
    activeQuery = null
    error.value = null
    if (!q.trim()) {
      results.value = []
      resultsQuery.value = ''
      searching.value = false
      return
    }
    searching.value = true
    if (immediate) {
      void _execute(q, revision)
    } else {
      timer = setTimeout(() => {
        timer = null
        void _execute(q, revision)
      }, DEBOUNCE_MS)
    }
  }

  function runSearch(q: string) {
    scheduleSearch(q, false)
  }

  function submitSearch() {
    scheduleSearch(query.value, true)
  }

  return { query, results, resultsQuery, searching, error, modelState, runSearch, submitSearch }
})

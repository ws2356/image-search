// Verify directory names retain both ends when their available width changes.
// Author: Codex
// Created: 2026-11-22
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'
import { nextTick } from 'vue'
import MiddleEllipsis from '../src/components/MiddleEllipsis.vue'

let wrapper: VueWrapper
let width = 80
let resize: () => void

describe('middle ellipsis', () => {
  beforeEach(() => {
    width = 80
    vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => width)
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
      measureText: (text: string) => ({ width: [...text].length * 10 }),
    } as CanvasRenderingContext2D)
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: () => void) { resize = callback }
      observe() {}
      disconnect() {}
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('keeps a short name intact', () => {
    wrapper = mount(MiddleEllipsis, { props: { text: 'photos' } })
    expect(wrapper.text()).toBe('photos')
  })

  it('truncates the middle and exposes the full name to assistive technology', async () => {
    wrapper = mount(MiddleEllipsis, { props: { text: 'abcdefghijklmnop' } })
    await nextTick()
    expect(wrapper.text()).toBe('abcd…nop')
    expect(wrapper.attributes('aria-label')).toBe('abcdefghijklmnop')
  })

  it('restores the full name when the sidebar gets wider', async () => {
    wrapper = mount(MiddleEllipsis, { props: { text: 'abcdefghijklmnop' } })
    width = 200
    resize()
    await nextTick()
    expect(wrapper.text()).toBe('abcdefghijklmnop')
  })

  it('updates truncation when the name changes without splitting emoji', async () => {
    wrapper = mount(MiddleEllipsis, { props: { text: 'photos' } })
    await wrapper.setProps({ text: '📷abcdefghijklm📁' })
    expect(wrapper.text()).toBe('📷abc…lm📁')
  })
})

// Cover SnapGet's user-visible states and native bridge readiness.
// Author: Codex (GPT-5); Created: 2026-11-30
import { defineComponent } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import SnapGetView from '../src/snapget/SnapGetView.vue'
import { useSnapGetState, type ReceiveState, type SendState, type SnapGetApi } from '../src/snapget/bridge'

const receive: ReceiveState = {
  kind: 'receive', phase: 'transferring', device_name: 'My phone', payload_label: 'shared text',
  error_message: '', message: 'Receiving shared text', download_progress: 0,
  pin_code: '', text_content: '', file_path: '', image_count: 0, received_count: 0,
}
const send: SendState = {
  kind: 'send', phase: 'waiting', pc_name: 'My computer', peer_device_name: '',
  file_count: 2, filenames: ['photo.jpg', 'notes.txt'], content_type: 'image/jpeg',
  address: '192.168.1.2:8000', qr_image: 'data:image/png;base64,test',
}

afterEach(() => {
  delete (window as unknown as { pywebview?: unknown }).pywebview
  vi.useRealTimers()
})

describe('SnapGet views', () => {
  it('shows PIN confirmation using the supplied session state', () => {
    const wrapper = mount(SnapGetView, { props: { state: { ...receive, phase: 'displaying_pin', pin_code: '012345' } } })
    expect(wrapper.get('[aria-label="Verification PIN"]').text()).toBe('012345')
    expect(wrapper.text()).toContain('Waiting for confirmation on your phone')
    wrapper.unmount()
  })

  it('shows batch progress from the Python view model', () => {
    const wrapper = mount(SnapGetView, { props: { state: { ...receive, image_count: 4, received_count: 2, download_progress: 0.5 } } })
    expect(wrapper.text()).toContain('50%')
    wrapper.unmount()
  })

  it('renders shared text literally and requests a native copy', async () => {
    const text = '<script>window.compromised = true</script>'
    const wrapper = mount(SnapGetView, { props: { state: { ...receive, phase: 'success', text_content: text } } })
    expect(wrapper.get('pre').text()).toBe(text)
    expect(wrapper.find('script').exists()).toBe(false)
    await wrapper.findAll('button').find(button => button.text() === 'Copy text')!.trigger('click')
    expect(wrapper.emitted('action')).toEqual([['copy_text']])
    expect(wrapper.text()).not.toContain('Cancel')
    wrapper.unmount()
  })

  it('reveals the delivered file through a native action', async () => {
    const wrapper = mount(SnapGetView, { props: { state: { ...receive, phase: 'success', file_path: '/Downloads/photo.jpg' } } })
    await wrapper.findAll('button').find(button => button.text() === 'Show in folder')!.trigger('click')
    expect(wrapper.emitted('action')).toEqual([['reveal_file']])
    wrapper.unmount()
  })

  it('removes QR credentials after expiry', async () => {
    const wrapper = mount(SnapGetView, { props: { state: send } })
    expect(wrapper.get('img').attributes('src')).toBe(send.qr_image)
    expect(wrapper.text()).toContain('photo.jpg')
    await wrapper.setProps({ state: { ...send, phase: 'expired', qr_image: '' } })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.text()).toContain('Share expired')
    expect(wrapper.text()).not.toContain('Cancel')
    wrapper.unmount()
  })

  it('shows delivery to the peer and dismisses the result', async () => {
    const wrapper = mount(SnapGetView, { props: { state: { ...send, phase: 'claimed', peer_device_name: 'Phone' } } })
    expect(wrapper.text()).toContain('Delivered to Phone')
    await wrapper.get('button').trigger('click')
    expect(wrapper.emitted('action')).toEqual([['dismiss']])
    wrapper.unmount()
  })

  it.each(['failed', 'timed_out', 'aborted', 'busy'])('shows a %s result', (phase) => {
    const wrapper = mount(SnapGetView, { props: { state: { ...receive, phase, error_message: 'Connection ended' } } })
    expect(wrapper.text()).toContain('Connection ended')
    expect(wrapper.text()).not.toContain('Cancel')
    wrapper.unmount()
  })
})

describe('SnapGet native bridge', () => {
  function connect(api: SnapGetApi) {
    (window as unknown as { pywebview: { api: SnapGetApi } }).pywebview = { api }
    window.dispatchEvent(new Event('pywebviewready'))
  }
  const Harness = defineComponent({ setup: useSnapGetState, template: '<div>{{ state.kind }} {{ error }}</div>' })

  it('waits for native injection and reads the latest state on first load', async () => {
    vi.useFakeTimers()
    const wrapper = mount(Harness)
    const getState = vi.fn().mockResolvedValue({ ...receive, phase: 'success', text_content: 'arrived before load' })
    connect({ get_state: getState } as unknown as SnapGetApi)
    await flushPromises()
    expect(wrapper.vm.state).toMatchObject({ kind: 'receive', text_content: 'arrived before load' })
    wrapper.unmount()
    await vi.advanceTimersByTimeAsync(1000)
    expect(getState).toHaveBeenCalledTimes(1)
  })

  it('serializes polling while a native response is pending', async () => {
    vi.useFakeTimers()
    let resolve!: (state: ReceiveState) => void
    const getState = vi.fn(() => new Promise<ReceiveState>(done => { resolve = done }))
    const wrapper = mount(Harness)
    connect({ get_state: getState } as unknown as SnapGetApi)
    await vi.advanceTimersByTimeAsync(1000)
    expect(getState).toHaveBeenCalledTimes(1)
    resolve(receive)
    await flushPromises()
    wrapper.unmount()
  })

  it('shows native action failures so copying cannot silently fail', async () => {
    const wrapper = mount(Harness)
    connect({
      get_state: vi.fn().mockResolvedValue(receive),
      copy_text: vi.fn().mockRejectedValue(new Error('Clipboard unavailable')),
    } as unknown as SnapGetApi)
    await flushPromises()
    await wrapper.vm.perform('copy_text')
    expect(wrapper.text()).toContain('Clipboard unavailable')
    wrapper.unmount()
  })
})

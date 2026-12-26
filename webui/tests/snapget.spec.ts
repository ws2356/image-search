// Cover SnapGet's user-visible states and native bridge readiness.
// Author: Codex (GPT-5); Created: 2026-11-30
import { defineComponent } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import SnapGetApp from '../src/snapget/SnapGetApp.vue'
import SnapGetView from '../src/snapget/SnapGetView.vue'
import { useSnapGetState, type HomeState, type ReceiveState, type SendState, type SnapGetApi, type SnapGetState } from '../src/snapget/bridge'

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
const home: HomeState = {
  kind: 'home', ready: true, pc_name: 'My computer', selection: null,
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
    await wrapper.findAll('button').find(button => button.text() === 'Close')!.trigger('click')
    expect(wrapper.emitted('action')).toEqual([['dismiss']])
    wrapper.unmount()
  })

  it.each(['waiting', 'claimed', 'expired'] as const)('can return home from a %s QR', async phase => {
    const wrapper = mount(SnapGetView, { props: { state: { ...send, phase } } })
    await wrapper.get('nav button').trigger('click')
    expect(wrapper.emitted('action')).toEqual([['go_home']])
    wrapper.unmount()
  })

  it.each(['failed', 'timed_out', 'aborted', 'busy'])('shows a %s result', (phase) => {
    const wrapper = mount(SnapGetView, { props: { state: { ...receive, phase, error_message: 'Connection ended' } } })
    expect(wrapper.text()).toContain('Connection ended')
    expect(wrapper.text()).not.toContain('Cancel')
    wrapper.unmount()
  })
})

describe('SnapGet homepage', () => {
  const options = { global: { stubs: { teleport: true } } }

  it('shows desktop sharing and receiver readiness without creating a QR', () => {
    const wrapper = mount(SnapGetView, { ...options, props: { state: home } })
    expect(wrapper.get('h1').text()).toBe('SnapGet')
    expect(wrapper.text()).toContain('Share to Phone')
    expect(wrapper.text()).toContain('Receive from Phone')
    expect(wrapper.get('[role="status"]').text()).toContain('My computer')
    expect(wrapper.find('.qr-code').exists()).toBe(false)
    expect(wrapper.emitted('action')).toBeUndefined()
    wrapper.unmount()
  })

  it.each([
    ['Paste from Clipboard', 'choose_clipboard'],
    ['Choose Files', 'choose_files'],
  ])('offers %s through native source selection', async (label, action) => {
    const wrapper = mount(SnapGetView, { ...options, props: { state: home } })
    await wrapper.get('.primary-action').trigger('click')
    await flushPromises()
    const option = wrapper.findAll('button').find(button => button.text().includes(label))!
    expect(option.exists()).toBe(true)
    await option.trigger('click')
    expect(wrapper.emitted('action')).toEqual([[action]])
    wrapper.unmount()
  })

  it('keeps the homepage unchanged when the source picker is canceled', async () => {
    const wrapper = mount(SnapGetView, { ...options, props: { state: home } })
    await wrapper.get('.primary-action').trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === 'Cancel')!.trigger('click')
    expect(wrapper.emitted('action')).toBeUndefined()
    wrapper.unmount()
  })

  it('shows a literal text preview and confirms only on request', async () => {
    const wrapper = mount(SnapGetView, { ...options, props: {
      state: { ...home, selection: {
        label: 'Rich text', content_type: 'text/html', file_count: 1, filenames: [],
        text_preview: '<script>unsafe()</script>',
      } },
    } })
    expect(wrapper.get('pre').text()).toBe('<script>unsafe()</script>')
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.emitted('action')).toBeUndefined()
    await wrapper.get('.primary-action').trigger('click')
    expect(wrapper.emitted('action')).toEqual([['confirm_share']])
    wrapper.unmount()
  })

  it('shows selected filenames and can clear a pending share', async () => {
    const wrapper = mount(SnapGetView, { ...options, props: {
      state: { ...home, selection: {
        label: 'Files', content_type: 'application/x-file-list', file_count: 2,
        filenames: ['photo.jpg', 'notes.txt'], text_preview: '',
      } },
    } })
    expect(wrapper.findAll('.selected-files li').map(file => file.text())).toEqual(['photo.jpg', 'notes.txt'])
    await wrapper.findAll('button').find(button => button.text() === 'Clear')!.trigger('click')
    expect(wrapper.emitted('action')).toEqual([['discard_selection']])
    wrapper.unmount()
  })

  it('disables sharing until the receiver is ready and during native actions', async () => {
    const wrapper = mount(SnapGetView, { ...options, props: { state: { ...home, ready: false } } })
    expect(wrapper.get('.primary-action').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('Starting SnapGet')
    await wrapper.setProps({ state: home, busy: true })
    expect(wrapper.get('.primary-action').attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('keeps errors visible beside the source selection', () => {
    const wrapper = mount(SnapGetView, { ...options, props: {
      state: home, error: 'The clipboard has no supported content.',
    } })
    expect(wrapper.get('[role="alert"]').text()).toContain('The clipboard has no supported content.')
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

  it('waits for the native methods and can select, share, and deliver a file', async () => {
    vi.useFakeTimers()
    const api: Partial<SnapGetApi> = {}
    Object.assign(window, { pywebview: { api } })
    const wrapper = mount(SnapGetApp, { global: { stubs: { teleport: true } } })
    await flushPromises()
    expect(wrapper.get('.primary-action').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)

    let state: SnapGetState = home
    Object.assign(api, {
      get_state: async () => state,
      choose_files: async () => {
        state = { ...home, selection: {
          label: 'Files', content_type: 'application/x-file-list', file_count: 1,
          filenames: ['notes.txt'], text_preview: '',
        } }
      },
      confirm_share: async () => {
        state = { ...send, file_count: 1, filenames: ['notes.txt'] }
      },
    })
    window.dispatchEvent(new Event('pywebviewready'))
    await flushPromises()
    expect(wrapper.get('.primary-action').attributes('disabled')).toBeUndefined()
    await wrapper.get('.primary-action').trigger('click')
    await wrapper.findAll('.source-option').find(button => button.text().includes('Choose Files'))!.trigger('click')
    await flushPromises()
    expect(wrapper.get('.selected-files').text()).toBe('notes.txt')

    await wrapper.get('.primary-action').trigger('click')
    await flushPromises()
    expect(wrapper.get('h1').text()).toBe('Scan to receive')
    expect(wrapper.get('.qr-code').attributes('src')).toBe(send.qr_image)

    state = { ...send, phase: 'claimed', peer_device_name: 'Phone' }
    await vi.advanceTimersByTimeAsync(200)
    expect(wrapper.text()).toContain('Delivered to Phone')
    expect(wrapper.find('.qr-code').exists()).toBe(false)
    wrapper.unmount()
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

  it('ignores a stale poll when returning to the homepage', async () => {
    vi.useFakeTimers()
    let finishPoll!: (state: SendState) => void
    const getState = vi.fn()
      .mockImplementationOnce(() => new Promise<SendState>(resolve => { finishPoll = resolve }))
      .mockResolvedValue(home)
    const goHome = vi.fn().mockResolvedValue(undefined)
    const wrapper = mount(Harness)
    connect({ get_state: getState, go_home: goHome } as unknown as SnapGetApi)
    await wrapper.vm.perform('go_home')
    expect(wrapper.vm.state.kind).toBe('home')
    finishPoll(send)
    await flushPromises()
    expect(wrapper.vm.state.kind).toBe('home')
    expect(goHome).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('prevents duplicate confirmation while the native action is pending', async () => {
    vi.useFakeTimers()
    let finishShare!: () => void
    const confirm = vi.fn(() => new Promise<void>(resolve => { finishShare = resolve }))
    const wrapper = mount(Harness)
    connect({ get_state: vi.fn().mockResolvedValue(home), confirm_share: confirm } as unknown as SnapGetApi)
    await flushPromises()
    const sharing = wrapper.vm.perform('confirm_share')
    await wrapper.vm.perform('confirm_share')
    expect(confirm).toHaveBeenCalledTimes(1)
    finishShare()
    await sharing
    expect(wrapper.vm.busy).toBe(false)
    wrapper.unmount()
  })
})

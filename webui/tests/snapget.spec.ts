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
const selectedFile: HomeState = {
  ...home,
  selection: {
    label: 'Files', content_type: 'application/x-file-list', file_count: 1,
    filenames: ['notes.txt'], text_preview: '',
  },
}

afterEach(() => {
  delete (window as unknown as { pywebview?: unknown }).pywebview
  vi.unstubAllGlobals()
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

  it('shows desktop sharing and receiver readiness with the install panel closed', () => {
    const wrapper = mount(SnapGetView, { ...options, props: { state: home } })
    expect(wrapper.get('h1').text()).toBe('SnapGet')
    expect(wrapper.text()).toContain('Share to Phone')
    expect(wrapper.text()).toContain('Receive from Phone')
    expect(wrapper.get('[role="status"]').text()).toContain('My computer')
    expect(wrapper.get('.mobile-install').attributes('open')).toBeUndefined()
    expect(wrapper.find('.qr-code').exists()).toBe(false)
    expect(wrapper.emitted('action')).toBeUndefined()
    wrapper.unmount()
  })

  it('shows the install QR and copies its link with an older native bridge', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    Object.assign(window, { pywebview: { api: { get_state: vi.fn().mockResolvedValue(home) } } })
    const wrapper = mount(SnapGetApp, options)
    await flushPromises()

    const install = wrapper.get('.receive-card details')
    await install.get('summary').trigger('click')
    expect(install.attributes('open')).toBeDefined()
    expect(install.get('img').attributes('src')).toContain('snapget-install-qr.svg')

    await install.get('button').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('https://www.boldman.net/snapget-install.html')
    expect(install.text()).toContain('Install link copied.')
    wrapper.unmount()
  })

  it('scrolls the receive card into view when the installation panel opens', async () => {
    const wrapper = mount(SnapGetView, { ...options, props: { state: home } })
    const card = wrapper.get('.receive-card')
    const install = card.get('details')
    const summary = install.get('summary')
    const scrollIntoView = vi.fn()
    Object.assign(card.element, { scrollIntoView })

    await summary.trigger('click')
    await vi.waitFor(() => expect(scrollIntoView).toHaveBeenCalledWith({ block: 'start', behavior: 'smooth' }))

    const closed = new Promise(resolve => install.element.addEventListener('toggle', resolve, { once: true }))
    await summary.trigger('click')
    await closed
    expect(scrollIntoView).toHaveBeenCalledOnce()
    wrapper.unmount()
  })

  it('offers the install link for manual copying if clipboard access is blocked', async () => {
    vi.stubGlobal('navigator', { clipboard: { writeText: vi.fn().mockRejectedValue(new Error('Blocked')) } })
    const wrapper = mount(SnapGetView, { ...options, props: { state: home } })
    const install = wrapper.get('.receive-card details')
    await install.get('summary').trigger('click')
    await install.get('button').trigger('click')
    await flushPromises()
    expect(install.get('input').element.value).toBe('https://www.boldman.net/snapget-install.html')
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

  it('offers only Share to Phone when a native selection is still pending', () => {
    const wrapper = mount(SnapGetView, { ...options, props: { state: selectedFile } })
    expect(wrapper.findAll('.send-card button').map(button => button.text())).toEqual(['Share to Phone'])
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

  it('waits for the native methods and immediately opens the QR for a selected file', async () => {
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
        state = selectedFile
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
    expect(wrapper.get('h1').text()).toBe('Scan to receive')
    expect(wrapper.get('.qr-code').attributes('src')).toBe(send.qr_image)
    expect(wrapper.get('.file-list').text()).toBe('notes.txt')

    state = { ...send, phase: 'claimed', peer_device_name: 'Phone' }
    await vi.advanceTimersByTimeAsync(200)
    expect(wrapper.text()).toContain('Delivered to Phone')
    expect(wrapper.find('.qr-code').exists()).toBe(false)
    wrapper.unmount()
  })

  it('stays home when the native picker is canceled even after QR creation previously failed', async () => {
    const wrapper = mount(Harness)
    let state: SnapGetState = home
    const chooseFiles = vi.fn().mockImplementationOnce(async () => { state = selectedFile })
      .mockResolvedValue(undefined)
    const confirm = vi.fn().mockRejectedValue(new Error('Could not create the share.'))
    connect({
      get_state: async () => state,
      choose_files: chooseFiles,
      confirm_share: confirm,
      discard_selection: async () => { state = home },
    } as unknown as SnapGetApi)
    await flushPromises()
    await wrapper.vm.perform('choose_files')
    expect(wrapper.vm.error).toContain('Could not create the share.')
    await wrapper.vm.perform('choose_files')
    expect(wrapper.vm.state).toEqual(home)
    expect(wrapper.vm.error).toBe('')
    expect(confirm).toHaveBeenCalledTimes(1)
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

  it('prevents duplicate file pickers while QR creation is pending', async () => {
    vi.useFakeTimers()
    let finishShare!: () => void
    const confirm = vi.fn(() => new Promise<void>(resolve => { finishShare = resolve }))
    let state: SnapGetState = home
    const chooseFiles = vi.fn(async () => { state = selectedFile })
    const wrapper = mount(Harness)
    connect({ get_state: async () => state, choose_files: chooseFiles, confirm_share: confirm } as unknown as SnapGetApi)
    await flushPromises()
    const sharing = wrapper.vm.perform('choose_files')
    await flushPromises()
    await wrapper.vm.perform('choose_files')
    expect(chooseFiles).toHaveBeenCalledTimes(1)
    expect(confirm).toHaveBeenCalledTimes(1)
    state = send
    finishShare()
    await sharing
    expect(wrapper.vm.state).toEqual(send)
    expect(wrapper.vm.busy).toBe(false)
    wrapper.unmount()
  })
})

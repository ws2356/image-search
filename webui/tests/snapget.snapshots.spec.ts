// Preserve the visible contract of each sharing screen after the Qt migration.
// Author: Codex (GPT-5); Created: 2026-11-30
import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import SnapGetView from '../src/snapget/SnapGetView.vue'
import type { SnapGetState, HomeState, ReceiveState, SendState } from '../src/snapget/bridge'

const receive: ReceiveState = {
  kind: 'receive', phase: 'connecting', device_name: 'My phone', payload_label: 'shared text',
  error_message: '', message: 'Connecting to My phone', download_progress: 0,
  pin_code: '', text_content: '', file_path: '', image_count: 0, received_count: 0,
}
const send: SendState = {
  kind: 'send', phase: 'waiting', pc_name: 'My computer', peer_device_name: '',
  file_count: 2, filenames: ['photo.jpg', 'notes.txt'], content_type: 'image/jpeg',
  address: '192.168.1.2:8000', qr_image: 'data:image/png;base64,test',
}
const screens: [string, SnapGetState][] = [
  ['connecting', receive],
  ['pin', { ...receive, phase: 'displaying_pin', pin_code: '012345' }],
  ['batch progress', { ...receive, phase: 'transferring', image_count: 4, received_count: 2, download_progress: 0.5 }],
  ['text received', { ...receive, phase: 'success', text_content: 'A shared note', message: 'Shared text received successfully.' }],
  ['file received', { ...receive, phase: 'success', file_path: '/Downloads/photo.jpg', message: 'Shared image received successfully.' }],
  ['failed', { ...receive, phase: 'failed', error_message: 'Connection lost' }],
  ['outgoing QR', send],
  ['outgoing delivered', { ...send, phase: 'claimed', peer_device_name: 'My phone', qr_image: '' }],
  ['outgoing expired', { ...send, phase: 'expired', qr_image: '' }],
]

it.each(screens)('%s screen', (name, state) => {
  const wrapper = mount(SnapGetView, { props: { state } })
  expect({
    heading: wrapper.get('h1').text(),
    content: wrapper.get('.share-body').text(),
    actions: wrapper.findAll('button').map(button => button.text()),
    showsQr: wrapper.find('img.qr-code').exists(),
  }).toMatchSnapshot()
  wrapper.unmount()
})

const home: HomeState = { kind: 'home', ready: true, pc_name: 'My computer', selection: null }
const homeScreens: [string, HomeState][] = [
  ['home', home],
  ['home with selection', { ...home, selection: {
    label: 'Rich text', content_type: 'text/html', file_count: 1,
    filenames: [], text_preview: 'A shared note',
  } }],
]

it.each(homeScreens)('%s screen', (name, state) => {
  const wrapper = mount(SnapGetView, { props: { state } })
  expect({
    heading: wrapper.get('h1').text(),
    sections: wrapper.findAll('h2').map(heading => heading.text()),
    actions: wrapper.findAll('button').map(button => button.text()),
    status: wrapper.get('[role="status"]').text(),
    selection: wrapper.find('.selection').exists() ? wrapper.get('.selection').text() : null,
  }).toMatchSnapshot()
  wrapper.unmount()
})

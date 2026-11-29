// Mount SnapGet with the same Vue runtime and design tokens as AuSearch.
// Author: Codex (GPT-5); Created: 2026-11-30
import { createApp } from 'vue'
import SnapGetApp from './SnapGetApp.vue'
import '../styles/tokens.css'

createApp(SnapGetApp).mount('#app')

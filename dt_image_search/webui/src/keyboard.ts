// Shared keyboard policy keeps navigation compatible with editing and dialogs.
// Author: Codex (GPT-6)
// Created: 2026-11-28

export const isMac = /Mac|iPhone|iPad/.test(navigator.platform)

export function primaryShortcut(key: string): string {
  return `${isMac ? '⌘' : 'Ctrl'} ${key}`
}

export function isPrimaryKey(event: KeyboardEvent): boolean {
  return isMac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey
}

export function isComposing(event: KeyboardEvent): boolean {
  return event.isComposing || event.keyCode === 229
}

export function isEditable(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && (
    target.isContentEditable || !!target.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"])')
  )
}

export function hasOpenOverlay(): boolean {
  return [...document.querySelectorAll<HTMLElement>('[role="dialog"], [role="alertdialog"], [role="menu"], [role="listbox"]')]
    .some((overlay) => {
      for (let element: HTMLElement | null = overlay; element; element = element.parentElement) {
        const style = getComputedStyle(element)
        if (element.hidden || element.getAttribute('aria-hidden') === 'true'
          || style.display === 'none' || style.visibility === 'hidden') return false
      }
      return true
    })
}

export function focusRegion(region: HTMLElement): void {
  const target = region.querySelector<HTMLElement>(
    '[tabindex="0"], input:not([disabled]), button:not([disabled]):not([tabindex="-1"]), a[href]',
  )
  ;(target ?? region).focus()
}

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { focusLinkedWindow, focusWindow, forgetWindowFocus, windowPaneReady } from './focusWindow'

const PATH = 'files/a.py'

/** A window with no pane yet, and a message box outside it. */
function page() {
  document.body.innerHTML = `
    <div class="file-window-wrapper" data-testid="file-window-${PATH}" tabindex="-1">
      <div class="file-window-body"></div>
    </div>
    <textarea data-testid="composer"></textarea>`
  return {
    wrapper: document.querySelector('.file-window-wrapper') as HTMLElement,
    composer: document.querySelector('textarea') as HTMLElement,
  }
}

/** The pane loads: an editor appears in the window. */
function loadPane(wrapper: HTMLElement) {
  const editor = document.createElement('div')
  editor.className = 'file-window-editor'
  editor.innerHTML = '<textarea></textarea>'
  wrapper.append(editor)
  return editor.querySelector('textarea') as HTMLElement
}

beforeEach(() => vi.useFakeTimers())

afterEach(() => {
  forgetWindowFocus(PATH)
  vi.useRealTimers()
  document.body.innerHTML = ''
})

describe('focusWindow', () => {
  it('takes the pane when there is one, else the window itself', () => {
    const { wrapper } = page()
    expect(focusWindow(PATH)).toBe(false)
    expect(document.activeElement).toBe(wrapper)
    const pane = loadPane(wrapper)
    expect(focusWindow(PATH)).toBe(true)
    expect(document.activeElement).toBe(pane)
  })
})

describe('a window that a link opened', () => {
  it('takes the focus into its pane once, when the pane is there', () => {
    const { wrapper } = page()
    focusLinkedWindow(PATH)
    expect(document.activeElement).toBe(wrapper)
    const pane = loadPane(wrapper)
    windowPaneReady(PATH)
    expect(document.activeElement).toBe(pane)

    // One use only: a later load of the same window takes nothing.
    wrapper.focus()
    windowPaneReady(PATH)
    expect(document.activeElement).toBe(wrapper)
  })

  it('does not take the focus from the message box during a slow load', () => {
    const { wrapper, composer } = page()
    focusLinkedWindow(PATH)
    composer.focus()
    loadPane(wrapper)
    windowPaneReady(PATH)
    expect(document.activeElement).toBe(composer)
  })

  it('drops an old request: a later open that no link made takes nothing', () => {
    const { wrapper } = page()
    focusLinkedWindow(PATH)
    vi.advanceTimersByTime(11_000)
    loadPane(wrapper)
    windowPaneReady(PATH)
    expect(document.activeElement).toBe(wrapper)
  })

  it('a window that never asked takes nothing', () => {
    const { wrapper } = page()
    loadPane(wrapper)
    windowPaneReady(PATH)
    expect(document.activeElement).toBe(document.body)
  })
})

/** The window's own element for `path`, found by its test id (a path may
 *  hold any character, so no selector is built from it). */
function windowElement(path: string): HTMLElement | null {
  const wanted = `file-window-${path}`
  for (const element of document.querySelectorAll<HTMLElement>('.file-window-wrapper')) {
    if (element.dataset.testid === wanted) return element
  }
  return null
}

/**
 * Puts the keyboard focus into the window of `path`: into the pane that
 * shows (the rendered Markdown, else the editor), else into the window
 * itself, so Escape reaches this window and not the one under it. A hidden
 * editor (under a rendered view) cannot take focus. Does nothing when the
 * window is not on the page. Returns true when a pane took the focus.
 */
export function focusWindow(path: string): boolean {
  const element = windowElement(path)
  const pane = element?.querySelector<HTMLElement>(
    '.wc-md-scroll, .file-window-editor:not([hidden]) .cm-content, .file-window-editor:not([hidden]) textarea',
  )
  ;(pane ?? element)?.focus()
  return pane != null
}

/** The windows that a link opened and whose pane has not loaded yet. */
const waitingForPane = new Set<string>()

/**
 * A window that a link opened takes the focus at once (the window itself,
 * so Escape closes it), and again when its pane is there, so the arrow keys
 * and Page Down scroll the text. Only a window opened from a link does this.
 */
export function focusLinkedWindow(path: string): void {
  if (!focusWindow(path)) waitingForPane.add(path)
}

/** The body of a window has a text: the pane exists now. */
export function windowPaneReady(path: string): void {
  if (waitingForPane.delete(path)) focusWindow(path)
}

/** The window closed: it asks for nothing any more. */
export function forgetWindowFocus(path: string): void {
  waitingForPane.delete(path)
}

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
 * window is not on the page.
 */
export function focusWindow(path: string): void {
  const element = windowElement(path)
  const pane = element?.querySelector<HTMLElement>(
    '.wc-md-scroll, .file-window-editor:not([hidden]) .cm-content, .file-window-editor:not([hidden]) textarea',
  )
  ;(pane ?? element)?.focus()
}

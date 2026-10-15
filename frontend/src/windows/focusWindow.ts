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

/** How long a link-opened window waits for its pane to take the focus. */
const LINK_FOCUS_MS = 10_000

/** The windows that a link opened and whose pane has not loaded yet, with
 *  the time of the click. */
const waitingForPane = new Map<string, number>()

/**
 * A window that a link opened takes the focus at once (the window itself,
 * so Escape closes it), and again when its pane is there, so the arrow keys
 * and Page Down scroll the text. Only a window opened from a link does this.
 */
export function focusLinkedWindow(path: string): void {
  if (!focusWindow(path)) waitingForPane.set(path, Date.now())
}

/**
 * The body of a window has a text: the pane exists now. A window that a link
 * opened takes the focus into it, once, and only when the focus is still on
 * the page body or on the window itself: a user who went on to type in the
 * message box keeps the focus there. A request older than `LINK_FOCUS_MS`
 * is dropped.
 */
export function windowPaneReady(path: string): void {
  const since = waitingForPane.get(path)
  if (since === undefined) return
  waitingForPane.delete(path)
  if (Date.now() - since > LINK_FOCUS_MS) return
  const active = document.activeElement
  if (active && active !== document.body && active !== windowElement(path)) return
  focusWindow(path)
}

/** The window closed: it asks for nothing any more. */
export function forgetWindowFocus(path: string): void {
  waitingForPane.delete(path)
}

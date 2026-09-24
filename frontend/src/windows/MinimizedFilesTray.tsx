import { useState } from 'react'

import { type FileWindowState, useWindowStore } from '../store/windowStore'

/** Past this many boxes, the rest collapse behind a single "+N" box. */
const MAX_VISIBLE = 6

function fileName(path: string): string {
  return path.split('/').pop() ?? path
}

/** The short badge in the corner of a box: the file's extension, upper-cased
 *  and clipped to four characters so an unusual one never blows out the box's
 *  width. A dotfile or an extension-less path (neither exists in v1, but this
 *  never assumes so) falls back to a bullet rather than showing nothing. */
function extensionLabel(path: string): string {
  const name = fileName(path)
  const dot = name.lastIndexOf('.')
  if (dot <= 0) return '•'
  return name.slice(dot + 1).toUpperCase().slice(0, 4)
}

/** D8's "ask before closing if dirty" rule, restated here (`FileWindow.tsx`'s
 *  own version is an inline banner inside the window itself, which a
 *  minimized window has no room, or need, to show — the window stays mounted
 *  but hidden, so this never has to duplicate its dirty/draft tracking, only
 *  ask the same question before calling the same `close`). */
function confirmDiscard(): boolean {
  return window.confirm('Discard unsaved changes?')
}

function MinimizedFileBox({ win }: { win: FileWindowState }) {
  const restore = useWindowStore((s) => s.restore)
  const close = useWindowStore((s) => s.close)
  const name = fileName(win.path)

  return (
    <li className="minimized-file">
      <button
        type="button"
        className="minimized-file-box"
        title={win.path}
        aria-label={`Restore ${name}`}
        onClick={() => restore(win.path)}
      >
        <span className="minimized-file-ext" aria-hidden="true">
          {extensionLabel(win.path)}
        </span>
        <span className="minimized-file-name">{name}</span>
        {win.dirty && <span className="minimized-file-dirty" title="Unsaved changes" aria-hidden="true" />}
      </button>
      <button
        type="button"
        className="minimized-file-close"
        aria-label={`Close ${name}`}
        onClick={(event) => {
          event.stopPropagation()
          if (win.dirty && !confirmDiscard()) return
          close(win.path)
        }}
      >
        ×
      </button>
    </li>
  )
}

/**
 * Minimized file windows (D8), as a stack of small boxes docked to the
 * canvas panel's own top-left corner — never the browser viewport, and never
 * the bottom-left chip bar this replaces (BUG report: that bar sat on top of
 * the Runs panel and had nothing to do with the canvas it was minimizing
 * files *from*). Rendered as a plain child of `Canvas.tsx`'s own `<main
 * className="canvas">` (`position: relative`), so it moves and resizes with
 * that dockview panel for free — no portal, no `ResizeObserver` needed.
 * Hidden entirely when nothing is minimized, the same "pay nothing for an
 * empty state" pattern `RunMonitor` uses.
 */
export function MinimizedFilesTray() {
  const windows = useWindowStore((s) => s.windows)
  const [expanded, setExpanded] = useState(false)
  const minimized = Object.values(windows).filter((win) => win.minimized)

  if (minimized.length === 0) return null

  const visible = expanded ? minimized : minimized.slice(0, MAX_VISIBLE)
  const hiddenCount = minimized.length - visible.length

  return (
    <ul className="minimized-tray" aria-label="Minimized files">
      {visible.map((win) => (
        <MinimizedFileBox key={win.path} win={win} />
      ))}
      {hiddenCount > 0 && (
        <li>
          <button
            type="button"
            className="minimized-file-more"
            aria-label={`Show ${hiddenCount} more minimized files`}
            onClick={() => setExpanded(true)}
          >
            +{hiddenCount}
          </button>
        </li>
      )}
      {expanded && minimized.length > MAX_VISIBLE && (
        <li>
          <button
            type="button"
            className="minimized-file-more"
            aria-label="Show fewer minimized files"
            onClick={() => setExpanded(false)}
          >
            Show less
          </button>
        </li>
      )}
    </ul>
  )
}

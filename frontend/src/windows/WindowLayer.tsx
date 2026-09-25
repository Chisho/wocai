import { useEffect } from 'react'
import { createPortal } from 'react-dom'

import { useWindowStore } from '../store/windowStore'
import { FileWindow } from './FileWindow'
import { shellArea, viewport } from './placement'

/**
 * Every open file window, rendered once through a portal straight onto
 * `document.body` (D8: "over the whole shell", not inside the canvas panel —
 * a window must float above every dockview panel, including the inspector
 * and the Assistant, not just the canvas). Sits above dockview and below the
 * toast layer (`app.css`'s z-index order); mounted once from `App.tsx`,
 * outside `Layout`. Minimized windows show as boxes docked to the canvas
 * panel's own top-left corner instead (`Canvas.tsx`'s `MinimizedFilesTray`),
 * not here — a minimized window stays mounted (`hidden`) inside this layer
 * so its unsaved draft survives the round trip, but has no visible chrome of
 * its own.
 */
export function WindowLayer({ projectId, inert = false }: { projectId: string; inert?: boolean }) {
  const paths = Object.keys(useWindowStore((s) => s.windows))
  const clampAll = useWindowStore((s) => s.clampAll)

  // Fix round 1, Important 3: `bounds="window"` on each `Rnd` only ever
  // constrains a drag/resize gesture already in progress — a window already
  // sitting somewhere is never touched again if the browser window itself
  // then shrinks underneath it, which can leave its title bar permanently
  // off-screen with nothing left to grab. `requestAnimationFrame` throttles
  // this to at most once per paint regardless of how many `resize` events
  // the browser fires while the user is still dragging the OS window edge.
  useEffect(() => {
    let frame: number | null = null
    const onResize = () => {
      if (frame !== null) return
      frame = requestAnimationFrame(() => {
        frame = null
        clampAll(viewport(), shellArea())
      })
    }
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('resize', onResize)
      if (frame !== null) cancelAnimationFrame(frame)
    }
  }, [clampAll])

  return createPortal(
    // `inert` while the Settings overlay covers the screen (BUG-032).
    <div className="window-layer" inert={inert}>
      {paths.map((path) => (
        <FileWindow key={path} projectId={projectId} path={path} />
      ))}
    </div>,
    document.body,
  )
}

import { useRef, useState } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { EdgeView } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'

/**
 * BUG-030: the edges no endpoint is left to draw on (`undrawableEdges`),
 * listed over the canvas so they are never invisible, each with a delete
 * that takes the same route and the same confirmation as deleting a drawn
 * edge (`Canvas.tsx`'s `onEdgesDelete`). Renders nothing when there are none.
 */
export function UndrawableEdges({ projectId, edges }: { projectId: string; edges: EdgeView[] }) {
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const [deleting, setDeleting] = useState<ReadonlySet<string>>(new Set())
  // Refuses a second click on the same edge before `deleting` has rendered.
  const pendingRef = useRef(new Set<string>())

  if (edges.length === 0) return null

  const remove = (edge: EdgeView) => {
    if (pendingRef.current.has(edge.id)) return
    if (!window.confirm('Remove this connection?')) return
    pendingRef.current.add(edge.id)
    setDeleting(new Set(pendingRef.current))
    api
      .disconnect(projectId, edge.id)
      .then((res) => replaceFromServer(res.project))
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
      .finally(() => {
        pendingRef.current.delete(edge.id)
        setDeleting(new Set(pendingRef.current))
      })
  }

  const count = edges.length === 1 ? '1 connection' : `${edges.length} connections`
  return (
    // `status`, not `alert`: a polite announcement when it appears — it is
    // a standing condition of the canvas, not an interruption.
    <section className="undrawable-edges" role="status" aria-label="Connections that cannot be drawn">
      <p className="undrawable-edges-head">
        {count} cannot be drawn: both of its ends are gone from the canvas.
      </p>
      <ul>
        {edges.map((edge) => (
          <li key={edge.id}>
            <span className="undrawable-edges-type">{edge.type}</span>
            <code title={`${edge.source} → ${edge.target}`}>
              {edge.source} → {edge.target}
            </code>
            <button
              type="button"
              aria-label={`Delete connection ${edge.source} to ${edge.target}`}
              disabled={deleting.has(edge.id)}
              onClick={() => remove(edge)}
            >
              Delete
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

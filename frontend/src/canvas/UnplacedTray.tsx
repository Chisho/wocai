import { useState } from 'react'

import { ApiError, api } from '../api/client'
import type { OutputEntry } from '../api/runTypes'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { useWindowStore } from '../store/windowStore'
import { runFileEntry } from './unplaced'

function errorMessage(failure: unknown): string {
  if (failure instanceof ApiError && failure.detail) {
    return `${failure.message} — ${failure.detail}`
  }
  return failure instanceof Error ? failure.message : 'Something went wrong'
}

/**
 * Files on disk with no node pointing at them (SPEC §12). Two sources:
 * something copied into `files/` by hand, and — since Phase 2 — whatever the
 * latest run of each agent produced but did not declare as an output.
 *
 * That second source is what makes CR-002 delta B safe. Only declared outputs
 * become Output nodes, so without this list an agent's scratch scripts and
 * intermediate files would sit on disk with nothing in the app pointing at
 * them, which is "the canvas never lies" failing in the quiet direction.
 *
 * A `files/` entry is draggable, same as before: dropping one onto the
 * canvas gives it a node (`POST /nodes`, `PlaceFile`). A run's own file is
 * different (D5): `PlaceFile` now refuses it outright — a run file has no
 * node of its own — so it instead offers "Promote to template", which reads
 * the agent's current output template, appends this file's name, and PATCHes
 * the whole template back in one call.
 *
 * A dockview panel of its own (D7) — resized, moved and closed by the shell
 * like every other panel, so this renders its list plainly rather than as a
 * floating, collapsible overlay the way it did over the canvas before.
 */
export function UnplacedTray() {
  const projectId = useCanvasStore((s) => s.projectId)
  const unplaced = useCanvasStore((s) => s.unplaced)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const openWindow = useWindowStore((s) => s.open)
  const pushToast = useToastStore((s) => s.push)
  const [promoting, setPromoting] = useState<string | null>(null)

  const promote = (path: string, entry: { agent: string; name: string }) => {
    if (!projectId) return
    setPromoting(path)
    api
      .getAgentSettings(projectId, entry.agent)
      .then((settings) => {
        const outputs: OutputEntry[] = [...settings.outputs, { name: entry.name, description: '', pin: null }]
        return api.updateAgentSettings(projectId, entry.agent, { outputs })
      })
      .then((res) => replaceFromServer(res.project))
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
      .finally(() => setPromoting((current) => (current === path ? null : current)))
  }

  return (
    <div className="unplaced-tray">
      <p className="unplaced-tray-hint">
        On disk with no node. A files/ entry drags onto the canvas; a run's own file promotes to its
        agent's output template instead — a run file has no node of its own.
      </p>
      {unplaced.length === 0 ? (
        <p className="unplaced-tray-empty">Nothing unplaced.</p>
      ) : (
        <ul className="unplaced-tray-list">
          {unplaced.map((path) => {
            const runFile = runFileEntry(path)
            if (runFile) {
              return (
                <li key={path} title={path} className="unplaced-tray-run-file">
                  <button type="button" className="link" onClick={() => openWindow(path)}>
                    {path}
                  </button>
                  <button type="button" disabled={promoting === path} onClick={() => promote(path, runFile)}>
                    Promote to template
                  </button>
                </li>
              )
            }
            return (
              <li
                key={path}
                title={path}
                draggable
                onDragStart={(event) => {
                  event.dataTransfer.setData('application/wocai-unplaced', path)
                  event.dataTransfer.effectAllowed = 'copy'
                }}
              >
                <button type="button" className="link" onClick={() => openWindow(path)}>
                  {path}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

import { useCallback, useEffect, useState } from 'react'
import { History as HistoryIcon, Redo2, Undo2 } from 'lucide-react'

import { api } from '../api/client'
import type { ApiError } from '../api/client'
import type { HistoryConflict } from '../api/historyTypes'
import { useCanvasStore } from '../store/canvasStore'
import { useHistoryStore } from '../store/historyStore'
import { useToastStore } from '../store/toastStore'
import { ConflictDialog } from './ConflictDialog'
import { entryLabel } from './format'

/**
 * The Undo / Redo / History buttons, the keyboard shortcut, and the two
 * things a refusal can put on screen: the conflict dialog (history_conflict,
 * with a "force" retry) and a brief error line for every other refusal.
 *
 * "History" opens (or focuses) the History panel through the shell
 * (`shell/Layout.tsx`, D7) rather than a store flag of its own — the panel
 * is now a normal dockview panel, closed and reopened like any other.
 */
export function HistoryControls({
  projectId,
  shortcuts = true,
  onOpenHistory,
}: {
  projectId: string
  /** False while Settings covers the shell: a Ctrl+Z there must not undo a
   *  project edit the user cannot see. */
  shortcuts?: boolean
  onOpenHistory: () => void
}) {
  const cursor = useHistoryStore((s) => s.cursor)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const [conflicts, setConflicts] = useState<{ which: 'undo' | 'redo'; list: HistoryConflict[] } | null>(
    null,
  )
  // One request at a time: a second click or shortcut while the first is
  // in flight would be refused as out of date at best, and at worst undo
  // the entry the first one just made.
  const [busy, setBusy] = useState(false)

  // `expect` pins the request to the entry the button was drawn for, so a
  // click that lands after another client moved history is refused
  // (history_out_of_date) rather than undoing something else.
  const revert = useCallback(
    (which: 'undo' | 'redo', force = false) => {
      const head = which === 'undo' ? cursor.undo : cursor.redo
      if (!head || busy) return
      const call = which === 'undo' ? api.undo : api.redo
      setBusy(true)
      call(projectId, { expect: head.id, force })
        .then((res) => {
          replaceFromServer(res.project)
          setConflicts(null)
        })
        .catch((failure: ApiError) => {
          if (failure.code === 'history_conflict' && failure.detail) {
            setConflicts({ which, list: JSON.parse(failure.detail) as HistoryConflict[] })
            return
          }
          // Nothing to undo, out of date, a run or turn in progress: say so
          // briefly. The buttons follow the cursor, so the next frame or
          // resync settles what they should read.
          setConflicts(null)
          pushToast({ kind: 'error', message: failure.message })
        })
        .finally(() => setBusy(false))
    },
    [projectId, cursor, busy, replaceFromServer, pushToast],
  )

  // Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z / Ctrl+Y — but never inside a text
  // field or the CodeMirror editor, which own their own undo stacks.
  useEffect(() => {
    if (!shortcuts) return
    const onKey = (event: KeyboardEvent) => {
      const target = event.target
      if (target instanceof Element && target.closest('input, textarea, .cm-editor') !== null) return
      if (!(event.ctrlKey || event.metaKey)) return
      const key = event.key.toLowerCase()
      if (key === 'z' && !event.shiftKey) {
        event.preventDefault()
        revert('undo')
      } else if ((key === 'z' && event.shiftKey) || key === 'y') {
        event.preventDefault()
        revert('redo')
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [revert, shortcuts])

  return (
    <>
      <button
        type="button"
        className="wc-icon-btn"
        disabled={!cursor.undo || busy}
        aria-label={cursor.undo ? `Undo: ${entryLabel(cursor.undo)}` : 'Undo'}
        title={cursor.undo ? `Undo: ${entryLabel(cursor.undo)}` : 'Nothing to undo'}
        onClick={() => revert('undo')}
      >
        <Undo2 aria-hidden="true" />
      </button>
      <button
        type="button"
        className="wc-icon-btn"
        disabled={!cursor.redo || busy}
        aria-label={cursor.redo ? `Redo: ${entryLabel(cursor.redo)}` : 'Redo'}
        title={cursor.redo ? `Redo: ${entryLabel(cursor.redo)}` : 'Nothing to redo'}
        onClick={() => revert('redo')}
      >
        <Redo2 aria-hidden="true" />
      </button>
      <button type="button" className="wc-icon-btn" aria-label="History" title="History" onClick={onOpenHistory}>
        <HistoryIcon aria-hidden="true" />
      </button>
      {conflicts && (
        <ConflictDialog
          conflicts={conflicts.list}
          onForce={() => revert(conflicts.which, true)}
          onCancel={() => setConflicts(null)}
        />
      )}
    </>
  )
}

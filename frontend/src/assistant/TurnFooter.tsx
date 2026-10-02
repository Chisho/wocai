import { useEffect, useState } from 'react'
import { Copy } from 'lucide-react'

import { ApiError, api } from '../api/client'
import type { TurnView } from '../api/assistantTypes'
import type { HistoryConflict } from '../api/historyTypes'
import { ConflictDialog } from '../history/ConflictDialog'
import { pricesFor } from '../money'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useHistoryStore } from '../store/historyStore'
import { useToastStore } from '../store/toastStore'
import { footerLine } from './format'
import { Spark } from './WorkingIndicator'

type TurnRange = { undoable: boolean; count: number; later: number; undone: boolean }

/**
 * The footer of a turn that ended (SPEC §6): the time, the tokens, the cache
 * hit rate, the cost, Copy and "Undo this turn". A failed or stopped turn
 * says so.
 */
export function TurnFooter({ turn, projectId }: { turn: TurnView; projectId: string }) {
  const models = useAppStore((s) => s.models)
  const cursor = useHistoryStore((s) => s.cursor)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const [conflicts, setConflicts] = useState<HistoryConflict[] | null>(null)
  const [range, setRange] = useState<TurnRange | null>(null)

  // What "Undo this turn" would revert, from the server's own range
  // (BUG-021): the history store keeps the newest 200 entries only, so an
  // older turn that the server can still revert keeps its button. Asked
  // again when the cursor moves: an undo or a later write changes the answer.
  useEffect(() => {
    let stale = false
    api
      .turnRange(projectId, turn.turn_id)
      .then((res) => {
        if (!stale) setRange(res)
      })
      .catch(() => {
        if (!stale) setRange(null)
      })
    return () => {
      stale = true
    }
  }, [projectId, turn.turn_id, cursor])

  const undoTurn = (force: boolean) => {
    api
      .undoTurn(projectId, turn.turn_id, force)
      .then((res) => {
        replaceFromServer(res.project)
        setConflicts(null)
      })
      .catch((failure: ApiError) => {
        if (failure.code === 'history_conflict' && failure.detail) {
          setConflicts(JSON.parse(failure.detail) as HistoryConflict[])
          return
        }
        setConflicts(null)
        pushToast({ kind: 'error', message: failure.message })
      })
  }

  const reply = turn.messages.filter((text) => text.trim() !== '').join('\n\n')
  const copy = () => {
    if (!navigator.clipboard) {
      pushToast({ kind: 'error', message: 'The browser does not let Wocai copy here.' })
      return
    }
    navigator.clipboard.writeText(reply).then(
      () => pushToast({ kind: 'info', message: 'Copied the reply.' }),
      () => pushToast({ kind: 'error', message: 'The browser did not let Wocai copy the reply.' }),
    )
  }

  const line = footerLine(turn, pricesFor(models, turn.model))
  return (
    <div className={`wc-turn-meta ${line.tone}`} data-testid="turn-footer">
      {line.tone === 'done' && <Spark done />}
      <span className="wc-turn-summary">{line.text}</span>
      <button type="button" className="wc-icon-btn" aria-label="Copy the reply" title="Copy the reply" disabled={reply === ''} onClick={copy}>
        <Copy className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      </button>
      {range?.undoable && (
        <button type="button" className="wc-btn plain wc-turn-undo" onClick={() => undoTurn(false)}>
          {`Undo this turn${range.later > 0 ? ` and the ${range.later} change${range.later === 1 ? '' : 's'} made after it` : ''}`}
        </button>
      )}
      {range?.undone && <span className="wc-turn-undone">Undone</span>}
      {conflicts && <ConflictDialog conflicts={conflicts} onForce={() => undoTurn(true)} onCancel={() => setConflicts(null)} />}
    </div>
  )
}

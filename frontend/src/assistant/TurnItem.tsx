import { useEffect, useState } from 'react'

import { ApiError, api } from '../api/client'
import type { TurnView } from '../api/assistantTypes'
import type { HistoryConflict } from '../api/historyTypes'
import { ConflictDialog } from '../history/ConflictDialog'
import { useCanvasStore } from '../store/canvasStore'
import { useHistoryStore } from '../store/historyStore'
import { useToastStore } from '../store/toastStore'
import { useOpenWindow } from '../windows/useOpenWindow'
import { AttachmentChip } from './AttachmentChip'
import { stepLabel, turnStatusLabel } from './format'
import { Markdown } from '../markdown/Markdown'
import { ToolCard } from './ToolCard'

type TurnRange = { undoable: boolean; count: number; later: number; undone: boolean }

export function TurnItem({ turn, projectId }: { turn: TurnView; projectId: string }) {
  const live = turn.status === 'running'
  const [showSteps, setShowSteps] = useState(live)
  // Expanded while the turn runs; collapse once it finishes, so a manual
  // toggle back open on a past turn is not undone later. Adjusted during
  // render when `live` flips (React's pattern for state that follows a
  // prop), not in an effect.
  const [wasLive, setWasLive] = useState(live)
  if (wasLive !== live) {
    setWasLive(live)
    if (!live) setShowSteps(false)
  }
  const open = live || showSteps

  const cursor = useHistoryStore((s) => s.cursor)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const openWindow = useOpenWindow()
  const pushToast = useToastStore((s) => s.push)
  const [conflicts, setConflicts] = useState<HistoryConflict[] | null>(null)
  const [range, setRange] = useState<TurnRange | null>(null)

  // What "Undo this turn" would revert, from the server's own range
  // (BUG-021): the history store's window is the newest 200 entries, not
  // the log, so an older turn the server would still revert must not lose
  // its button. Asked once the turn has ended and again whenever the
  // cursor moves — an undo or a later write changes the answer.
  useEffect(() => {
    if (live) return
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
  }, [live, projectId, turn.turn_id, cursor])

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

  return (
    <li className={`turn turn-${turn.status}`}>
      <div className="turn-user">{turn.user_text}</div>

      {turn.attachments.length > 0 && (
        <div className="turn-attachments">
          {turn.attachments.map((path) => (
            <AttachmentChip key={path} path={path} onOpen={() => openWindow(path)} />
          ))}
        </div>
      )}

      {turn.steps.length > 0 && (
        <div className="turn-steps">
          <button type="button" className="link" onClick={() => setShowSteps(!showSteps)}>
            {open ? '▾' : '▸'} {turn.steps.length} steps
          </button>
          {open && (
            <ol>
              {turn.steps.map((step, index) =>
                step.kind === 'tool_call' || step.kind === 'tool_result' ? (
                  <ToolCard key={index} step={step} />
                ) : (
                  <li key={index} className={`turn-step turn-step-${step.kind}`}>
                    {stepLabel(step)}
                  </li>
                ),
              )}
            </ol>
          )}
        </div>
      )}

      {/* Every reply the turn has given, in order — persisted as each one
          happens (D10), so it shows live while the turn runs, stays after it
          ends (a failed or cancelled turn included) and survives a reload.
          A blank entry (a loop event with nothing to say) renders nothing. */}
      {turn.messages
        .filter((text) => text.trim() !== '')
        .map((text, index) => (
          <div key={index} className="turn-reply">
            <Markdown text={text} onOpenProjectFile={openWindow} />
          </div>
        ))}

      {turn.status !== 'running' && (
        <div className="turn-changelog" title={turn.changes.map((c) => c.paths.join(', ')).filter(Boolean).join('\n')}>
          {turn.changelog}
        </div>
      )}

      <div className="turn-status">{turnStatusLabel(turn)}</div>

      {!live && range?.undoable && (
        <button type="button" className="turn-undo" onClick={() => undoTurn(false)}>
          Undo this turn{range.later > 0 ? ` and the ${range.later} change${range.later === 1 ? '' : 's'} made after it` : ''}
        </button>
      )}
      {!live && range?.undone && <span className="turn-undone">Undone</span>}
      {conflicts && (
        <ConflictDialog conflicts={conflicts} onForce={() => undoTurn(true)} onCancel={() => setConflicts(null)} />
      )}
    </li>
  )
}

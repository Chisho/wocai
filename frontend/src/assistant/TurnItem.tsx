import { useState } from 'react'

import type { TurnView } from '../api/assistantTypes'
import { Markdown } from '../markdown/Markdown'
import { useOpenLink } from '../markdown/useOpenLink'
import { useOpenWindow } from '../windows/useOpenWindow'
import { AttachmentChip } from './AttachmentChip'
import { stepLabel } from './format'
import { ToolCard } from './ToolCard'
import { TurnFooter } from './TurnFooter'
import { WorkingIndicator } from './WorkingIndicator'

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

  const openWindow = useOpenWindow()
  const openLink = useOpenLink(projectId)
  const replies = turn.messages.filter((text) => text.trim() !== '')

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
                  <li key={index} className={`turn-step turn-step-${step.kind}${step.is_error ? ' turn-step-error' : ''}`}>
                    {stepLabel(step)}
                  </li>
                ),
              )}
            </ol>
          )}
        </div>
      )}

      {/* Every reply the turn has given, in order: in the live view while the
          turn runs, and in the turn's end record after it ends (a failed or
          cancelled turn included), so it survives a reload. An interrupted
          turn has its messages in assistant.log only. A blank entry (a
          message with no text) renders nothing. */}
      {replies.map((text, index) => (
        <div key={index} className="turn-reply">
          <Markdown text={text} onOpenProjectFile={openLink} />
        </div>
      ))}

      {/* A turn that finished with no reply text never shows an empty answer
          (BUG-040). A failed or stopped turn says why in its footer. */}
      {turn.status === 'finished' && replies.length === 0 && (
        <p className="turn-no-reply">The Assistant ended this turn with no reply.</p>
      )}

      {turn.status !== 'running' && (
        <div className="turn-changelog" title={turn.changes.map((c) => c.paths.join(', ')).filter(Boolean).join('\n')}>
          {turn.changelog}
        </div>
      )}

      {live ? <WorkingIndicator turn={turn} /> : <TurnFooter turn={turn} projectId={projectId} />}
    </li>
  )
}

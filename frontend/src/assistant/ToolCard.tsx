import { useState } from 'react'

import type { Step } from '../api/assistantTypes'
import { stepLabel, toolCardSummary } from './format'

/**
 * One `tool_call`/`tool_result` step, collapsed by default (TASK-057): the
 * tool's name and a one-word outcome sit in the summary line always visible;
 * expanding shows the arguments (a call) or the result text (a result) —
 * `stepLabel`'s full line, already capped at 200 characters server-side
 * (`STEP_TEXT_CAP`). A reply or an "end" step is not a tool card — those
 * render as plain lines in `TurnItem`, unaffected by this collapse state.
 */
export function ToolCard({ step }: { step: Step }) {
  const [open, setOpen] = useState(false)
  return (
    <li className={`tool-card tool-card-${step.kind}${step.is_error ? ' tool-card-error' : ''}`}>
      <button type="button" className="tool-card-summary" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="tool-card-caret">{open ? '▾' : '▸'}</span>
        <span className="tool-card-label">{toolCardSummary(step)}</span>
      </button>
      {open && <pre className="tool-card-detail">{stepLabel(step)}</pre>}
    </li>
  )
}

import type { TurnView } from '../api/assistantTypes'
import { formatDuration } from '../time'
import { useNow } from '../useNow'
import { formatTokens } from './format'
import { stepWords, workingState } from './working'

const RAYS = [0, 1, 2, 3, 4, 5].map((index) => {
  const angle = (index * Math.PI) / 3 - Math.PI / 2
  const at = (radius: number) => ({ x: (8 + radius * Math.cos(angle)).toFixed(2), y: (8 + radius * Math.sin(angle)).toFixed(2) })
  return { index, from: at(2.5), to: at(7) }
})

/** Wocai's spark: six rays; each second ray grows and gets smaller. The
 *  CSS moves it (`.wc-spark`); with reduce motion it does not move. */
export function Spark({ done = false }: { done?: boolean }) {
  return (
    <svg className={`wc-spark${done ? ' done' : ''}`} viewBox="0 0 16 16" aria-hidden="true">
      {RAYS.map(({ index, from, to }) => (
        <line key={index} className={index % 2 === 1 ? 'odd' : undefined} x1={from.x} y1={from.y} x2={to.x} y2={to.y} />
      ))}
    </svg>
  )
}

/**
 * The working indicator at the end of a running turn (SPEC §6,
 * WorkingIndicator.md): the spark, the line of the current step, and the
 * elapsed time with the tokens (never below 0: a clock that is behind the
 * server's would give a negative time). Screen readers hear the line when the step
 * changes, not the timer.
 */
export function WorkingIndicator({ turn }: { turn: TurnView }) {
  const now = useNow(1_000)
  const { lead, target } = stepWords(turn)
  const tokens = turn.usage_known ? turn.usage.prompt_tokens + turn.usage.completion_tokens : 0
  return (
    <div className="wc-thinking" data-testid="working-indicator" data-state={workingState(turn)}>
      <Spark />
      <span className="wc-verb" role="status" aria-live="polite">
        {target ? (
          <>
            {lead} <code>{target}</code>…
          </>
        ) : (
          `${lead}…`
        )}
      </span>
      <span className="wc-elapsed">
        {`${formatDuration(Math.max(0, now - Date.parse(turn.created_at)))} · ${tokens > 0 ? `${formatTokens(tokens)} tokens` : 'Esc to stop'}`}
      </span>
    </div>
  )
}

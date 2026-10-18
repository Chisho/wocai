import { costLabel, pricesFor } from '../money'
import { useAppStore } from '../store/appStore'
import { orderedTurns, useAssistantStore } from '../store/assistantStore'
import { hitRateLabel } from '../store/runStore'
import { useUserStore } from '../store/userStore'
import { compactedLabel, formatTokens } from './format'
import { meterState } from './meter'

const RADIUS = 5.5
const CIRCLE = 2 * Math.PI * RADIUS

/**
 * The context meter of the message box (Composer.md). The tokens are those of
 * the last turn that has some (a new turn has none until its first request
 * answers, and the meter keeps showing the turn before it), so the window is the window of the model that turn used, not
 * of the model chosen now; the tooltip names that model when the two differ.
 * The tooltip also gives the cache hit rate and the cost of the last turn.
 */
export function ContextMeter() {
  const turn = useAssistantStore((s) => orderedTurns(s.turns).findLast((candidate) => candidate.context_tokens !== null))
  const chosen = useUserStore((s) => s.settings?.assistant_model ?? null)
  const models = useAppStore((s) => s.models)
  const contextWindow = models.find((model) => model.label === turn?.model)?.context_window ?? null
  const state = meterState(turn?.context_tokens ?? null, contextWindow)
  if (state.kind === 'none' || !turn) return null

  const tokens = state.tokens.toLocaleString('en-US')
  const other = turn.model !== null && turn.model !== chosen ? ` (model ${turn.model})` : ''
  const tip = [
    state.kind === 'share' && contextWindow !== null
      ? `${tokens} of ${contextWindow.toLocaleString('en-US')} tokens in the last request${other}`
      : `${tokens} tokens in the last request${other}`,
    hitRateLabel(turn.usage, turn.usage_known, turn.cache_reported),
    compactedLabel(turn.compactions),
    `last turn ${costLabel(turn.usage, turn.usage_known, pricesFor(models, turn.model))}`,
  ]
    .filter(Boolean)
    .join(' · ')

  return (
    <span className={`wc-ctx${state.kind === 'share' && state.amber ? ' high' : ''}`} title={tip} role="img" aria-label={`Context: ${tip}`}>
      {state.kind === 'share' && (
        <svg viewBox="0 0 14 14" aria-hidden="true">
          <circle className="track" cx="7" cy="7" r={RADIUS} />
          <circle className="value" cx="7" cy="7" r={RADIUS} strokeDasharray={`${(CIRCLE * Math.min(state.share, 1)).toFixed(2)} ${CIRCLE.toFixed(2)}`} />
        </svg>
      )}
      <span aria-hidden="true">{state.kind === 'share' ? `${Math.round(state.share * 100)}%` : `${formatTokens(state.tokens)} tokens`}</span>
    </span>
  )
}

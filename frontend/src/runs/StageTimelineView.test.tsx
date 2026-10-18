import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import type { RunView, StageState } from '../api/runTypes'
import { StageTimeline } from './StageTimelineView'

const stage = (over: Partial<StageState>): StageState => ({
  folder: '10-extract',
  status: 'finished',
  attempts: 1,
  started_at: null,
  finished_at: null,
  iterations: 4,
  usage: { prompt_tokens: 1_000, completion_tokens: 50, cached_tokens: 820 },
  usage_known: true,
  cache_reported: true,
  attempt_cache_reported: false,
  masking: [],
  compactions: [],
  attempt_iterations: 4,
  attempt_usage: { prompt_tokens: 1_000, completion_tokens: 50, cached_tokens: 820 },
  outputs: [],
  reason: null,
  ended_by: 'finish_stage',
  ...over,
})

const run = (stages: StageState[]): RunView => ({ budget: null, stages }) as unknown as RunView

afterEach(() => cleanup())

const row = (folder: string) => screen.getByText(folder).closest('li')!

describe('StageTimeline', () => {
  it('shows the hit rate only for a stage whose usage is known and whose cache was reported', () => {
    render(
      <StageTimeline
        run={run([
          stage({ folder: '10-reported' }),
          stage({ folder: '20-silent', cache_reported: false }),
          stage({ folder: '30-unknown', usage_known: false }),
        ])}
      />,
    )
    expect(row('10-reported').textContent).toContain('82% cached')
    expect(row('20-silent').textContent).not.toContain('cached')
    expect(row('30-unknown').textContent).not.toContain('cached')
  })

  it('counts the masking clearings of a stage, and says nothing when there were none', () => {
    render(
      <StageTimeline
        run={run([
          stage({
            folder: '10-masked',
            masking: [
              { attempt: 1, iteration: 6, count: 3, estimated_tokens: 21_000 },
              { attempt: 1, iteration: 9, count: 2, estimated_tokens: 12_500 },
            ],
          }),
          stage({ folder: '20-once', masking: [{ attempt: 1, iteration: 4, count: 1, estimated_tokens: 20_000 }] }),
          stage({ folder: '30-plain' }),
        ])}
      />,
    )
    const masked = screen.getByText('Masking: 2 clearings')
    expect(masked.getAttribute('title')).toBe('Cleared 5 old tool results, about 33,500 tokens.')
    expect(row('20-once').textContent).toContain('Masking: 1 clearing')
    expect(row('30-plain').textContent).not.toContain('Masking')
  })

  it('shows the chip beside the masking chip', () => {
    const done = {
      attempt: 1, iteration: 6, trigger: 'estimate', messages: 42, span_tokens: 9_000, summary_tokens: 1_800,
      usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 }, usage_reported: true, cache_reported: false,
      outcome: 'done', failure: null,
    } as const
    render(
      <StageTimeline
        run={run([
          stage({ folder: '10-both', masking: [{ attempt: 1, iteration: 4, count: 1, estimated_tokens: 20_000 }], compactions: [done, done] }),
          stage({ folder: '20-failed', compactions: [{ ...done, outcome: 'failed', failure: 'empty' }] }),
          stage({ folder: '30-plain' }),
        ])}
      />,
    )
    const chip = screen.getByText('Compacted 2×')
    expect(chip.getAttribute('title')).toBe('2 summaries replaced 84 messages, about 3,600 summary tokens in all.')
    expect(chip.previousElementSibling?.textContent).toBe('Masking: 1 clearing')
    expect(row('20-failed').textContent).toContain('Compaction failed')
    expect(row('30-plain').textContent).not.toContain('Compact')
  })
})

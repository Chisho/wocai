import { describe, expect, it } from 'vitest'

import type { StaleNote } from '../api/runTypes'
import { formatWhen } from '../time'
import { staleSentence } from './stale'

const note: StaleNote = {
  run: 'r1',
  made_by: '30-report',
  stage: '20-classify',
  based_on: '2026-10-24T09:15:00Z',
  stage_run: 't1',
  since: '2026-10-25T08:05:00Z',
}

describe('staleSentence', () => {
  it('builds the stale sentence', () => {
    // The times as the panels say them (time.ts); the words as the backend's
    // `stale_sentence` says them.
    const now = new Date()
    expect(staleSentence(note)).toBe(
      `Stale. Run r1 made this file in stage 30-report from the results of 20-classify of ${formatWhen(note.based_on, now)}. ` +
        `Stage run t1 made new results of 20-classify on ${formatWhen(note.since, now)}. ` +
        'To make this file again, run stage 30-report alone, or run the agent.',
    )
  })
})

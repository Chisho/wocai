import { describe, expect, it } from 'vitest'

import type { StaleNote } from '../api/runTypes'
import { staleSentence } from './stale'

// Local times of this year, so the sentence does not depend on the time
// zone of the machine or on the year the test runs in.
const year = new Date().getFullYear()
const at = (m: number, d: number, h: number, min: number) => new Date(year, m - 1, d, h, min).toISOString()

const note: StaleNote = {
  run: 'r1',
  made_by: '30-report',
  stage: '20-classify',
  based_on: at(10, 24, 9, 15),
  stage_run: 't1',
  since: at(10, 25, 8, 5),
}

describe('staleSentence', () => {
  it('builds the stale sentence', () => {
    // The words of the backend's `stale_sentence`; each time as a day and a
    // time, so that the order of the two results shows.
    expect(staleSentence(note)).toBe(
      'Stale. Run r1 made this file in stage 30-report from the results of 20-classify of 24 Oct 09:15. ' +
        'Stage run t1 made new results of 20-classify on 25 Oct 08:05. ' +
        'To make this file again, run stage 30-report alone, or run the agent.',
    )
  })

  it('says the two times of one day apart', () => {
    const sameDay = { ...note, based_on: at(10, 25, 7, 0), since: at(10, 25, 8, 5) }
    expect(staleSentence(sameDay)).toContain('of 25 Oct 07:00. Stage run t1 made new results of 20-classify on 25 Oct 08:05.')
  })
})

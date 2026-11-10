import { describe, expect, it } from 'vitest'

import type { StageState } from '../api/runTypes'
import { endedLabel, hardStop, limitText, stageDuration, stageGlyph } from './stageTimeline'

const stage = (over: Partial<StageState>): StageState => ({
  folder: '10-extract',
  status: 'pending',
  attempts: 1,
  started_at: null,
  finished_at: null,
  time_limit_s: null,
  session_file: null,
  sandbox: null,
  copilot_version: null,
  outputs: [],
  reason: null,
  ended_by: null,
  ...over,
})

describe('endedLabel', () => {
  it('names each way a stage can end, and nothing for finish-stage or no end yet', () => {
    expect(endedLabel(stage({ ended_by: 'finish_stage' }))).toBeNull()
    expect(endedLabel(stage({}))).toBeNull()
    expect(endedLabel(stage({ ended_by: 'no_result' }))).toBe('Ended without finish-stage')
    expect(endedLabel(stage({ ended_by: 'copilot_error' }))).toBe('Copilot error')
    expect(endedLabel(stage({ ended_by: 'time_limit' }))).toBe('Time limit')
    expect(endedLabel(stage({ ended_by: 'fail_stage' }))).toBe('Ended with fail-stage')
    expect(endedLabel(stage({ ended_by: 'internal_error' }))).toBe('Internal error')
    expect(endedLabel(stage({ ended_by: 'cancelled' }))).toBe('Stopped')
  })
})

describe('hardStop', () => {
  it('names the time limit of the stage', () => {
    expect(hardStop(stage({ status: 'failed', ended_by: 'time_limit', time_limit_s: 1_200 }))).toBe(
      'Hard stop — this stage passed its time limit of 20 min. Raise the time limit in the agent’s settings, then resume.',
    )
  })
  it('does not invent a limit when the stage has no record of it', () => {
    expect(hardStop(stage({ status: 'failed', ended_by: 'time_limit' }))).toBe(
      'Hard stop — this stage passed its time limit. Raise the time limit in the agent’s settings, then resume.',
    )
  })
  it('is null for every other ending', () => {
    expect(hardStop(stage({ status: 'failed', ended_by: 'copilot_error' }))).toBeNull()
    expect(hardStop(stage({ status: 'failed', ended_by: 'no_result' }))).toBeNull()
    expect(hardStop(stage({ status: 'finished', ended_by: 'finish_stage' }))).toBeNull()
  })
})

describe('limitText', () => {
  it('gives whole minutes in minutes, else seconds, as the backend does', () => {
    expect(limitText(1_200)).toBe('20 min')
    expect(limitText(90)).toBe('90 s')
  })
})

describe('stageGlyph', () => {
  it('has one glyph per status', () => {
    for (const status of ['pending', 'running', 'finished', 'failed', 'skipped', 'cancelled', 'interrupted'] as const) {
      expect(stageGlyph(status)).not.toBe('')
    }
  })
})

describe('stageDuration', () => {
  it('formats a finished stage from its timestamps', () => {
    expect(stageDuration(stage({ started_at: '2026-09-18T10:00:00Z', finished_at: '2026-09-18T10:01:05Z' }), 0)).toBe('1m 05s')
  })
  it('uses now for a running stage', () => {
    const now = Date.parse('2026-09-18T10:00:30Z')
    expect(stageDuration(stage({ status: 'running', started_at: '2026-09-18T10:00:00Z' }), now)).toBe('30s')
  })
  it('is empty before a stage starts', () => {
    expect(stageDuration(stage({}), 0)).toBe('')
  })
})

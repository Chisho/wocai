import { describe, expect, it } from 'vitest'

import type { ProjectStatus } from '../api/types'
import { statusLine, statusTextTone, statusTone } from './status'

const now = new Date(2026, 9, 1, 15, 30)
const minutesAgo = (minutes: number) => new Date(now.getTime() - minutes * 60_000).toISOString()

const status = (overrides: Partial<ProjectStatus>): ProjectStatus => ({
  kind: 'idle',
  run_kind: null,
  agent: null,
  stage: null,
  stage_index: null,
  stage_count: null,
  started_at: null,
  ended_at: null,
  assistant_working: false,
  ...overrides,
})

describe('statusLine (R14)', () => {
  it('a running agent run: the stage, its position and the time it runs', () => {
    const running = status({ kind: 'running', run_kind: 'agent', stage: '20-extract', stage_index: 2, stage_count: 3, started_at: minutesAgo(1) })
    expect(statusLine(running, now)).toBe('Running · stage 20 (2 of 3) · 1 min')
    expect(statusTone(running)).toBe('running')
    expect(statusTextTone(running)).toBe('running')
  })

  it('the status line of a running stage run gives its position', () => {
    const running = status({ kind: 'running', run_kind: 'stage', stage: '20-classify', stage_index: 2, stage_count: 3 })
    expect(statusLine(running, now)).toBe('Running · stage 20 (2 of 3)')
    expect(statusLine({ ...running, started_at: minutesAgo(1) }, now)).toBe('Running · stage 20 (2 of 3) · 1 min')
  })

  it('a running script run', () => {
    expect(statusLine(status({ kind: 'running', run_kind: 'script', started_at: minutesAgo(0.2) }), now)).toBe('Running a script · 12 s')
  })

  it('a failed run names its stage', () => {
    const failed = status({ kind: 'failed', run_kind: 'agent', stage: '30-check', ended_at: minutesAgo(5) })
    expect(statusLine(failed, now)).toBe('Failed at stage 30')
    expect(statusTone(failed)).toBe('danger')
    expect(statusTextTone(failed)).toBe('failed')
  })

  it('a finished run says the day', () => {
    const finished = status({ kind: 'finished', run_kind: 'agent', ended_at: new Date(2026, 8, 30, 17, 48).toISOString() })
    expect(statusLine(finished, now)).toBe('Finished · Yesterday')
    expect(statusTone(finished)).toBe('success')
  })

  it('no runs yet', () => {
    expect(statusLine(status({}), now)).toBe('No runs yet')
    expect(statusTone(status({}))).toBe('idle')
  })

  it('the Assistant works: said when no run runs', () => {
    expect(statusLine(status({ assistant_working: true }), now)).toBe('Assistant is working…')
    expect(statusTone(status({ assistant_working: true }))).toBe('running')
    const both = status({ kind: 'running', run_kind: 'agent', stage: '10-a', stage_index: 1, stage_count: 1, started_at: minutesAgo(2), assistant_working: true })
    expect(statusLine(both, now)).toBe('Running · stage 10 (1 of 1) · 2 min')
  })

  it('a cancelled and an interrupted run', () => {
    expect(statusLine(status({ kind: 'cancelled', ended_at: minutesAgo(10) }), now)).toBe('Cancelled · Today')
    expect(statusLine(status({ kind: 'interrupted', stage: '20-b' }), now)).toBe('Interrupted at stage 20')
    expect(statusTone(status({ kind: 'cancelled' }))).toBe('warning')
  })
})

import { describe, expect, it } from 'vitest'

import { parseRunPath } from './runPath'

describe('parseRunPath', () => {
  it('parses a run folder file into agent/runId/rest', () => {
    expect(parseRunPath('agents/a/runs/r1/report.md')).toEqual({ agent: 'a', runId: 'r1', rest: ['report.md'] })
  })

  it('keeps a nested tail as separate segments, not joined', () => {
    expect(parseRunPath('agents/a/runs/r1/sub/nested.csv')).toEqual({
      agent: 'a',
      runId: 'r1',
      rest: ['sub', 'nested.csv'],
    })
  })

  it('allows an empty rest — the run folder root itself', () => {
    expect(parseRunPath('agents/a/runs/r1')).toEqual({ agent: 'a', runId: 'r1', rest: [] })
  })

  it('is null for anything not shaped like agents/<agent>/runs/<run-id>[/...]', () => {
    expect(parseRunPath('files/a.csv')).toBeNull()
    expect(parseRunPath('agents/a/soul.md')).toBeNull()
    expect(parseRunPath('agents/a/workflow/10-x/rules.md')).toBeNull()
    expect(parseRunPath('agents/a/workspace/scratch.py')).toBeNull()
  })
})

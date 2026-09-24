import { describe, expect, it } from 'vitest'

import { runFileEntry } from './unplaced'

describe('runFileEntry', () => {
  it('parses a run file path into its agent and its run-relative name', () => {
    expect(runFileEntry('agents/scanner/runs/20260101-000000/report.md')).toEqual({
      agent: 'scanner',
      name: 'report.md',
    })
  })

  it('returns null for a files/ entry', () => {
    expect(runFileEntry('files/data.csv')).toBeNull()
  })

  it('returns null for a path that merely contains "runs" somewhere else', () => {
    expect(runFileEntry('agents/scanner/workspace/runs/x.txt')).toBeNull()
  })

  it('returns null for a path one segment too short to be a run file', () => {
    expect(runFileEntry('agents/scanner/runs/20260101-000000')).toBeNull()
  })
})

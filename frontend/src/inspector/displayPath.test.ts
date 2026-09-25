import { describe, expect, it } from 'vitest'

import { displayPathFor, primaryFilePath, vscodeKindFor } from './displayPath'

describe('displayPathFor', () => {
  it('is the node\'s own path for every non-Output type', () => {
    expect(displayPathFor({ type: 'agent', path: 'agents/x', resolved_path: null })).toBe('agents/x')
    expect(displayPathFor({ type: 'input', path: 'files/a.csv', resolved_path: null })).toBe('files/a.csv')
    expect(displayPathFor({ type: 'script', path: 'agents/x/workspace/run.py', resolved_path: null })).toBe(
      'agents/x/workspace/run.py',
    )
  })

  it('is the resolved run file for a materialized Output, never the declaring agent.json', () => {
    expect(
      displayPathFor({
        type: 'output',
        path: 'agents/x/agent.json',
        resolved_path: 'agents/x/runs/20260101-000000/report.md',
      }),
    ).toBe('agents/x/runs/20260101-000000/report.md')
  })

  it('is null for a placeholder Output — nothing produced yet, nothing to open', () => {
    expect(displayPathFor({ type: 'output', path: 'agents/x/agent.json', resolved_path: null })).toBeNull()
  })
})

describe('primaryFilePath', () => {
  it("is an agent's soul.md, not its folder", () => {
    expect(primaryFilePath({ type: 'agent', path: 'agents/x', resolved_path: null })).toBe('agents/x/soul.md')
  })

  it("is a stage's rules.md, not its folder", () => {
    expect(
      primaryFilePath({ type: 'stage', path: 'agents/x/workflow/10-y', resolved_path: null }),
    ).toBe('agents/x/workflow/10-y/rules.md')
  })

  it('is the file itself for input and script', () => {
    expect(primaryFilePath({ type: 'input', path: 'files/a.csv', resolved_path: null })).toBe('files/a.csv')
    expect(primaryFilePath({ type: 'script', path: 'agents/x/workspace/run.py', resolved_path: null })).toBe(
      'agents/x/workspace/run.py',
    )
  })

  it("is an Output's resolved run file, or null for a placeholder", () => {
    expect(
      primaryFilePath({
        type: 'output',
        path: 'agents/x/agent.json',
        resolved_path: 'agents/x/runs/r1/report.md',
      }),
    ).toBe('agents/x/runs/r1/report.md')
    expect(primaryFilePath({ type: 'output', path: 'agents/x/agent.json', resolved_path: null })).toBeNull()
  })
})

describe('vscodeKindFor', () => {
  it('names a folder for an agent and a stage, a file for every other node', () => {
    expect(vscodeKindFor('agent')).toBe('folder')
    expect(vscodeKindFor('stage')).toBe('folder')
    expect(vscodeKindFor('input')).toBe('file')
    expect(vscodeKindFor('script')).toBe('file')
    expect(vscodeKindFor('output')).toBe('file')
  })
})

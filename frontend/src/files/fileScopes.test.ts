import { describe, expect, it } from 'vitest'

import { canImportInto, crumbs, isImportSource, isRecord, isScopeRoot, scopeOf } from './fileScopes'

describe('scopeOf', () => {
  it('puts files/ in Inputs, agents/ and environment/ in Workflow, and nothing else in a scope', () => {
    expect(scopeOf('files')).toBe('inputs')
    expect(scopeOf('files/notes/a.md')).toBe('inputs')
    expect(scopeOf('agents/a/workspace/x.py')).toBe('workflow')
    expect(scopeOf('environment/requirements.in')).toBe('workflow')
    expect(scopeOf('canvas.json')).toBeNull()
    expect(scopeOf('stray/x.txt')).toBeNull()
  })

  it('knows the three scope roots', () => {
    expect(isScopeRoot('files')).toBe(true)
    expect(isScopeRoot('agents')).toBe(true)
    expect(isScopeRoot('environment')).toBe(true)
    expect(isScopeRoot('agents/a')).toBe(false)
  })
})

describe('canImportInto (R9)', () => {
  it('takes files/, its sub-folders, and an agent workspace or workflow folder', () => {
    expect(canImportInto('files')).toBe(true)
    expect(canImportInto('files/notes/old')).toBe(true)
    expect(canImportInto('agents/a/workspace')).toBe(true)
    expect(canImportInto('agents/a/workspace/data')).toBe(true)
    expect(canImportInto('agents/a/workflow/10-extract')).toBe(true)
  })

  it('refuses every other folder', () => {
    expect(canImportInto('agents')).toBe(false)
    expect(canImportInto('agents/a')).toBe(false)
    expect(canImportInto('agents/a/runs/r1')).toBe(false)
    expect(canImportInto('environment')).toBe(false)
    expect(canImportInto('')).toBe(false)
    expect(canImportInto('files//x')).toBe(false)
  })
})

describe('isImportSource (R9)', () => {
  it('takes files/**, an agent workspace and a run folder', () => {
    expect(isImportSource('files/a.csv')).toBe(true)
    expect(isImportSource('agents/a/workspace/tool.py')).toBe(true)
    expect(isImportSource('agents/a/runs/r1/report.md')).toBe(true)
    expect(isImportSource('agents/a/runs/r1/out/table.csv')).toBe(true)
  })

  it('refuses run.json, a soul, a stage rule, the environment and the store-owned files', () => {
    expect(isImportSource('agents/a/runs/r1/run.json')).toBe(false)
    expect(isImportSource('agents/a/soul.md')).toBe(false)
    expect(isImportSource('agents/a/workflow/10-x/rules.md')).toBe(false)
    expect(isImportSource('environment/requirements.in')).toBe(false)
    expect(isImportSource('canvas.json')).toBe(false)
    expect(isImportSource('history/log.jsonl')).toBe(false)
  })
})

describe('isRecord', () => {
  it('is true for a run folder and every path in it', () => {
    expect(isRecord('agents/a/runs/r1')).toBe(true)
    expect(isRecord('agents/a/runs/r1/report.md')).toBe(true)
    expect(isRecord('agents/a/runs/r1/sub/nested.csv')).toBe(true)
  })

  it('is false everywhere else', () => {
    expect(isRecord('agents/a/runs')).toBe(false)
    expect(isRecord('files/a.csv')).toBe(false)
    expect(isRecord('agents/a/soul.md')).toBe(false)
    expect(isRecord('agents/a/workflow/10-x/rules.md')).toBe(false)
    expect(isRecord('agents/a/workspace/scratch.py')).toBe(false)
    expect(isRecord('agents/a/workspace/runs/x.txt')).toBe(false)
  })
})

describe('crumbs', () => {
  it('gives each folder from the top down', () => {
    expect(crumbs('agents/a/runs')).toEqual([
      { name: 'agents', path: 'agents' },
      { name: 'a', path: 'agents/a' },
      { name: 'runs', path: 'agents/a/runs' },
    ])
  })
})

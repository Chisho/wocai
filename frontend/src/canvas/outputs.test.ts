import { describe, expect, it } from 'vitest'

import type { NodeView } from '../api/types'
import { nameInRun, outputId, outputsOf, parseOutputId, templateFromOutputNodes } from './outputs'

const node = (overrides: Partial<NodeView>): NodeView => ({
  id: 'x',
  type: 'input',
  path: 'files/x.txt',
  position: null,
  parent: null,
  label: 'x.txt',
  status: 'ok',
  description: null,
  pin: null,
  resolved_path: null,
  template_error: null,
  ...overrides,
})

describe('outputsOf', () => {
  it('keeps only Output rows docked to the given agent, in server order', () => {
    const nodes = [
      node({ id: 'agents/a', type: 'agent', path: 'agents/a', label: 'a' }),
      node({ id: 'out:agents/a:b.md', type: 'output', parent: 'agents/a', label: 'b.md' }),
      node({ id: 'out:agents/a:a.md', type: 'output', parent: 'agents/a', label: 'a.md' }),
      node({ id: 'agents/other', type: 'agent', path: 'agents/other', label: 'other' }),
      node({ id: 'out:agents/other:c.md', type: 'output', parent: 'agents/other', label: 'c.md' }),
    ]
    expect(outputsOf(nodes, 'agents/a').map((n) => n.id)).toEqual(['out:agents/a:b.md', 'out:agents/a:a.md'])
  })

  it('is empty for an agent with no output template entries', () => {
    const nodes = [node({ id: 'agents/a', type: 'agent', path: 'agents/a', label: 'a' })]
    expect(outputsOf(nodes, 'agents/a')).toEqual([])
  })

  it('excludes stage rows, which dock to the same agent id', () => {
    const nodes = [
      node({ id: 'agents/a/workflow/10-x', type: 'stage', parent: 'agents/a', label: '10-x' }),
    ]
    expect(outputsOf(nodes, 'agents/a')).toEqual([])
  })
})

describe('parseOutputId', () => {
  it('splits a derived id into its agent node id and its template name', () => {
    expect(parseOutputId('out:agents/a:report.md')).toEqual({ agent: 'agents/a', name: 'report.md' })
  })

  it('splits on the first colon only, so a name may itself contain one', () => {
    expect(parseOutputId('out:agents/a:notes:v2.md')).toEqual({ agent: 'agents/a', name: 'notes:v2.md' })
  })

  it('returns null for anything without the out: prefix', () => {
    expect(parseOutputId('agents/a')).toBeNull()
  })

  it('returns null when there is no agent, or no name, either side of the colon', () => {
    expect(parseOutputId('out::report.md')).toBeNull()
    expect(parseOutputId('out:agents/a:')).toBeNull()
    expect(parseOutputId('out:agents/a')).toBeNull()
  })
})

describe('outputId', () => {
  it('builds the id parseOutputId reverses', () => {
    const id = outputId('agents/a', 'report.md')
    expect(id).toBe('out:agents/a:report.md')
    expect(parseOutputId(id)).toEqual({ agent: 'agents/a', name: 'report.md' })
  })
})

describe('nameInRun', () => {
  it('reads the template name from a run file path', () => {
    expect(nameInRun('agents/a/runs/r1/report.md')).toBe('report.md')
  })

  it('keeps every segment after the run id, so a nested name round-trips', () => {
    expect(nameInRun('agents/a/runs/r1/sub/report.md')).toBe('sub/report.md')
  })

  it('returns null for anything not shaped like a run file', () => {
    expect(nameInRun('files/a.csv')).toBeNull()
    expect(nameInRun('agents/a/workspace/scratch.py')).toBeNull()
    expect(nameInRun('agents/a/runs/r1')).toBeNull()
  })
})

describe('templateFromOutputNodes', () => {
  it('reads name/description/pin straight off the derived Output rows', () => {
    const outputs = [
      node({ type: 'output', label: 'report.md', description: 'The report.', pin: 'r1' }),
      node({ type: 'output', label: 'draft.md', description: null, pin: null }),
    ]
    expect(templateFromOutputNodes(outputs)).toEqual([
      { name: 'report.md', description: 'The report.', pin: 'r1' },
      { name: 'draft.md', description: '', pin: null },
    ])
  })

  it('is empty for no Output rows', () => {
    expect(templateFromOutputNodes([])).toEqual([])
  })
})

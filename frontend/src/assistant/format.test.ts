import { describe, expect, it } from 'vitest'

import {
  attachmentCapMessage,
  formatTokens,
  newlyImportedPaths,
  stepLabel,
  toolCardSummary,
  uploadCapMessage,
} from './format'
import type { Step } from '../api/assistantTypes'
import type { NodeView } from '../api/types'

const step = (overrides: Partial<Step>): Step => ({
  kind: 'tool_call', iteration: 1, text: '', tool: null, is_error: false, ...overrides,
})

describe('stepLabel', () => {
  it('names a tool call by its tool and the first argument line', () => {
    expect(stepLabel(step({ kind: 'tool_call', tool: 'add_node', text: 'add_node {"type": "agent", "name": "extractor"}' })))
      .toBe('add_node {"type": "agent", "name": "extractor"}')
  })
  it('marks a failed result', () => {
    expect(stepLabel(step({ kind: 'tool_result', tool: 'write_file', text: 'write_file: error — nope', is_error: true })))
      .toBe('✗ write_file: error — nope')
    expect(stepLabel(step({ kind: 'tool_result', tool: 'write_file', text: 'write_file: ok — Wrote 12', is_error: false })))
      .toBe('✓ write_file: ok — Wrote 12')
  })
  it('passes a reply through', () => {
    expect(stepLabel(step({ kind: 'reply', text: 'I will read the report first.' }))).toBe('I will read the report first.')
  })
})

describe('formatTokens', () => {
  it('gives small counts whole and large ones in thousands', () => {
    expect(formatTokens(950)).toBe('950')
    expect(formatTokens(2_100)).toBe('2.1k')
    expect(formatTokens(18_400)).toBe('18k')
  })
})

describe('toolCardSummary', () => {
  it('names the tool a call invoked', () => {
    expect(toolCardSummary(step({ kind: 'tool_call', tool: 'add_node', text: 'add_node {"type": "agent"}' })))
      .toBe('add_node')
  })
  it('names the tool and outcome of a result', () => {
    expect(toolCardSummary(step({ kind: 'tool_result', tool: 'write_file', is_error: false })))
      .toBe('write_file — ok')
    expect(toolCardSummary(step({ kind: 'tool_result', tool: 'write_file', is_error: true })))
      .toBe('write_file — error')
  })
})

describe('attachmentCapMessage', () => {
  it('says nothing while there is room', () => {
    expect(attachmentCapMessage(5, 3)).toBeNull()
    expect(attachmentCapMessage(17, 3)).toBeNull()
  })
  it('says how many of a batch were dropped when it would cross the cap', () => {
    expect(attachmentCapMessage(18, 5)).toBe(
      'A turn may carry at most 20 attachments; only 2 of 5 were added.',
    )
  })
  it('says the cap is already full when nothing more fits', () => {
    expect(attachmentCapMessage(20, 1)).toBe('A turn may carry at most 20 attachments.')
  })
})

describe('uploadCapMessage', () => {
  it('says nothing while the whole batch fits', () => {
    expect(uploadCapMessage(5, 3)).toBeNull()
    expect(uploadCapMessage(17, 3)).toBeNull()
  })
  it('refuses the whole batch and says so, never "N were added" (fix round 1, Important 2)', () => {
    expect(uploadCapMessage(18, 5)).toBe(
      'A turn may carry at most 20 attachments (18 already attached); none of these 5 were uploaded.',
    )
  })
  it('refuses the whole batch when already at the cap', () => {
    expect(uploadCapMessage(20, 1)).toBe(
      'A turn may carry at most 20 attachments (20 already attached); none of these 1 were uploaded.',
    )
  })
})

describe('newlyImportedPaths', () => {
  const node = (overrides: Partial<NodeView>): NodeView => ({
    id: 'n1',
    type: 'input',
    label: 'a',
    path: 'files/a.pdf',
    status: 'ok',
    description: null,
    parent: null,
    position: null,
    resolved_path: null,
    stale: null,
    template_error: null,
    ...overrides,
  })

  it('picks the Input nodes whose id was not already held', () => {
    const before = new Set(['n1'])
    const after = [node({ id: 'n1', path: 'files/old.pdf' }), node({ id: 'n2', path: 'files/new.pdf' })]
    expect(newlyImportedPaths(before, after)).toEqual(['files/new.pdf'])
  })

  it('ignores a non-input node even if its id is new', () => {
    const before = new Set<string>()
    const after = [node({ id: 'n9', type: 'script', path: 'agents/a/workflow/10-x/scripts/run.py' })]
    expect(newlyImportedPaths(before, after)).toEqual([])
  })

  it('finds nothing when every node was already held', () => {
    const before = new Set(['n1', 'n2'])
    const after = [node({ id: 'n1' }), node({ id: 'n2' })]
    expect(newlyImportedPaths(before, after)).toEqual([])
  })
})

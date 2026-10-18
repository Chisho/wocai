import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Step, TurnView } from '../api/assistantTypes'
import { WorkingIndicator } from './WorkingIndicator'
import { stepWords, workingState } from './working'

const turn = (steps: Step[], overrides: Partial<TurnView> = {}): TurnView => ({
  turn_id: 't1',
  project: 'demo',
  status: 'running',
  created_at: '2026-10-01T10:00:00Z',
  finished_at: null,
  requested_by: { kind: 'user', id: 'local' },
  user_text: 'fix it',
  attachments: [],
  reply_text: null,
  messages: [],
  changes: [],
  changelog: '',
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  compactions: [],
  iterations: 0,
  reason: null,
  model: 'glm',
  context_tokens: null,
  steps,
  ...overrides,
})

const call = (text: string, tool: string): Step => ({ kind: 'tool_call', iteration: 1, text, tool, is_error: false })

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-10-01T10:00:18Z'))
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('WorkingIndicator (R7)', () => {
  it('says Thinking… while it waits for the model', () => {
    expect(workingState(turn([]))).toBe('waiting')
    expect(stepWords(turn([]))).toEqual({ lead: 'Thinking', target: null })
  })

  it('names the tool and the file of a call', () => {
    const reading = turn([call('read_file {"path": "agents/a/runs/r1/stderr.txt"}', 'read_file')])
    expect(workingState(reading)).toBe('working')
    expect(stepWords(reading)).toEqual({ lead: 'Reading', target: 'stderr.txt' })
    // The text of a step is cut at 200 characters: the JSON may not parse.
    const cut = turn([call('run_script {"path": "agents/a/workspace/check_totals.py", "args": ["--very-lo', 'run_script')])
    expect(stepWords(cut)).toEqual({ lead: 'Running', target: 'check_totals.py' })
    expect(stepWords(turn([call('add_node {"type": "agent"}', 'add_node')]))).toEqual({ lead: 'Calling', target: 'add_node' })
  })

  it('goes back to Thinking… after a result, and is done when the turn ends', () => {
    const result: Step = { kind: 'tool_result', iteration: 1, text: 'read_file: ok — x', tool: 'read_file', is_error: false }
    expect(stepWords(turn([call('read_file {}', 'read_file'), result]))).toEqual({ lead: 'Thinking', target: null })
    expect(workingState(turn([], { status: 'finished' }))).toBe('done')
  })

  it('shows Thinking after a compact step', () => {
    const compact: Step = { kind: 'compact', iteration: 2, text: 'Context compacted: 42 messages → summary of about 1,800 tokens', tool: null, is_error: false }
    const after = turn([call('read_file {}', 'read_file'), compact])
    expect(workingState(after)).toBe('waiting')
    expect(stepWords(after)).toEqual({ lead: 'Thinking', target: null })
  })

  it('shows the elapsed time, then the tokens; before the first tokens it says Esc to stop', () => {
    const { rerender } = render(<WorkingIndicator turn={turn([])} />)
    expect(screen.getByText('18 s · Esc to stop')).toBeTruthy()
    rerender(<WorkingIndicator turn={turn([], { usage: { prompt_tokens: 2_000, completion_tokens: 100, cached_tokens: 0 } })} />)
    expect(screen.getByText('18 s · 2.1k tokens')).toBeTruthy()
    act(() => {
      vi.advanceTimersByTime(2_000)
    })
    expect(screen.getByText('20 s · 2.1k tokens')).toBeTruthy()
  })

  it('never shows a negative time when the clock is behind the start of the turn', () => {
    render(<WorkingIndicator turn={turn([], { created_at: '2026-10-01T10:05:00Z' })} />)
    expect(screen.getByText('0 s · Esc to stop')).toBeTruthy()
  })

  it('under reduced motion the line still changes; screen readers hear the verb, not the timer', () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('reduce'), media: query, addEventListener() {}, removeEventListener() {} }))
    const { rerender } = render(<WorkingIndicator turn={turn([])} />)
    const status = screen.getByRole('status')
    expect(status.getAttribute('aria-live')).toBe('polite')
    expect(status.textContent).toBe('Thinking…')
    rerender(<WorkingIndicator turn={turn([call('read_file {"path": "files/a.csv"}', 'read_file')])} />)
    expect(screen.getByRole('status').textContent).toBe('Reading a.csv…')
    expect(screen.getByRole('status').textContent).not.toContain(' s')
  })
})

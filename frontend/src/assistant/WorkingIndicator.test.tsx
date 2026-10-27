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
  reason: null,
  model: null,
  steps,
  ...overrides,
})

const call = (text: string, tool: string): Step => ({ kind: 'tool_call', text, tool, is_error: false })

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
  it('says Thinking… while it waits for Copilot', () => {
    expect(workingState(turn([]))).toBe('waiting')
    expect(stepWords(turn([]))).toEqual({ lead: 'Thinking', target: null })
  })

  it('names the tool of a call, as Copilot names it', () => {
    const viewing = turn([call('view {"path": "D:\\p\\files\\a.csv"}', 'view')])
    expect(workingState(viewing)).toBe('working')
    expect(stepWords(viewing)).toEqual({ lead: 'Calling', target: 'view' })
    expect(stepWords(turn([{ kind: 'tool_call', text: 'powershell wocai add-node', tool: null, is_error: false }]))).toEqual({
      lead: 'Calling',
      target: 'powershell',
    })
  })

  it('goes back to Thinking… after a result, and is done when the turn ends', () => {
    const result: Step = { kind: 'tool_result', text: 'ok', tool: 'view', is_error: false }
    expect(stepWords(turn([call('view {}', 'view'), result]))).toEqual({ lead: 'Thinking', target: null })
    expect(workingState(turn([], { status: 'finished' }))).toBe('done')
  })

  it('shows the elapsed time and Esc to stop, and no tokens', () => {
    render(<WorkingIndicator turn={turn([])} />)
    expect(screen.getByText('18 s · Esc to stop')).toBeTruthy()
    act(() => {
      vi.advanceTimersByTime(2_000)
    })
    expect(screen.getByText('20 s · Esc to stop')).toBeTruthy()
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
    rerender(<WorkingIndicator turn={turn([call('view {"path": "files/a.csv"}', 'view')])} />)
    expect(screen.getByRole('status').textContent).toBe('Calling view…')
    expect(screen.getByRole('status').textContent).not.toContain(' s')
  })
})

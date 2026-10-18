import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { TurnView } from '../api/assistantTypes'
import { useAppStore } from '../store/appStore'
import { TurnItem } from './TurnItem'

const NO_REPLY = 'The Assistant ended this turn with no reply.'

const turn = (overrides: Partial<TurnView> = {}): TurnView => ({
  turn_id: 't1',
  project: 'demo',
  status: 'finished',
  created_at: '2026-10-01T10:00:00Z',
  finished_at: '2026-10-01T10:00:30Z',
  requested_by: { kind: 'user', id: 'local' },
  user_text: 'run the extractor',
  attachments: [],
  reply_text: null,
  messages: [],
  changes: [],
  changelog: 'no changes',
  usage: { prompt_tokens: 900, completion_tokens: 100, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  compactions: [],
  iterations: 3,
  reason: null,
  model: 'glm',
  context_tokens: 900,
  steps: [],
  ...overrides,
})

beforeEach(() => {
  useAppStore.setState({ models: [] })
  vi.spyOn(api, 'turnRange').mockResolvedValue({ undoable: false, count: 0, later: 0, undone: false })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('TurnItem: a turn with no reply (BUG-040)', () => {
  it('says so when a finished turn has no message', () => {
    render(<TurnItem turn={turn()} projectId="demo" />)
    expect(screen.getByText(NO_REPLY)).toBeTruthy()
  })

  it('says so when every message is blank', () => {
    render(<TurnItem turn={turn({ messages: ['', '  \n'] })} projectId="demo" />)
    expect(screen.getByText(NO_REPLY)).toBeTruthy()
    expect(document.querySelector('.turn-reply')).toBeNull()
  })

  it('says nothing when the turn has a reply', () => {
    render(<TurnItem turn={turn({ messages: ['Done.'] })} projectId="demo" />)
    expect(screen.getByText('Done.')).toBeTruthy()
    expect(screen.queryByText(NO_REPLY)).toBeNull()
  })

  it('says nothing while the turn runs, and for a failed or stopped turn (the footer says why)', () => {
    const { unmount } = render(<TurnItem turn={turn({ status: 'running', finished_at: null })} projectId="demo" />)
    expect(screen.queryByText(NO_REPLY)).toBeNull()
    unmount()
    const failed = render(<TurnItem turn={turn({ status: 'failed', reason: 'budget used up' })} projectId="demo" />)
    expect(screen.queryByText(NO_REPLY)).toBeNull()
    failed.unmount()
    render(<TurnItem turn={turn({ status: 'cancelled' })} projectId="demo" />)
    expect(screen.queryByText(NO_REPLY)).toBeNull()
  })
})

describe('TurnItem: a compact step', () => {
  it('renders a compact step as its text', () => {
    const steps = [
      { kind: 'compact', iteration: 4, text: 'Context compacted: 1,042 messages → summary of about 1,800 tokens', tool: null, is_error: false },
      { kind: 'compact', iteration: 9, text: 'Context compaction failed: the summary was empty', tool: null, is_error: true },
    ] as const
    render(<TurnItem turn={turn({ steps: [...steps], status: 'running', finished_at: null })} projectId="demo" />)
    expect(screen.getByText('Context compacted: 1,042 messages → summary of about 1,800 tokens').className).toContain('turn-step-compact')
    expect(screen.getByText('Context compaction failed: the summary was empty')).toBeTruthy()
  })

  it('gives a failed compaction the error style, and a done one not', () => {
    const steps = [
      { kind: 'compact', iteration: 4, text: 'Context compacted: 42 messages → summary of about 1,800 tokens', tool: null, is_error: false },
      { kind: 'compact', iteration: 9, text: 'Context compaction failed: the summary was empty', tool: null, is_error: true },
    ] as const
    render(<TurnItem turn={turn({ steps: [...steps], status: 'running', finished_at: null })} projectId="demo" />)
    expect(screen.getByText('Context compaction failed: the summary was empty').className).toContain('turn-step-error')
    expect(screen.getByText('Context compacted: 42 messages → summary of about 1,800 tokens').className).not.toContain('turn-step-error')
  })
})

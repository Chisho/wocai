import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { TurnView } from '../api/assistantTypes'
import type { ModelView } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { TurnFooter } from './TurnFooter'

const turn = (overrides: Partial<TurnView> = {}): TurnView => ({
  turn_id: 't1',
  project: 'demo',
  status: 'finished',
  created_at: '2026-10-01T10:00:00Z',
  finished_at: '2026-10-01T10:00:30Z',
  requested_by: { kind: 'user', id: 'local' },
  user_text: 'add an agent',
  attachments: [],
  reply_text: null,
  messages: ['First part.', '', 'Second part.'],
  changes: [],
  changelog: 'added Agent "a"',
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

const glm = (prices: ModelView['prices']): ModelView =>
  ({ label: 'glm', base_url: 'https://x', model: 'glm', key_set: true, key_file: null, temperature: 0, max_tokens: 1, context_window: null, prices }) as ModelView

beforeEach(() => {
  useAppStore.setState({ models: [glm({ input: 2, cached_input: null, output: 10 })] })
  useCanvasStore.getState().reset()
  vi.spyOn(api, 'turnRange').mockResolvedValue({ undoable: true, count: 1, later: 0, undone: false })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('TurnFooter', () => {
  it('gives the time, the tokens and the cost of the turn', () => {
    render(<TurnFooter turn={turn()} projectId="demo" />)
    // 900 × $2 + 100 × $10 per million tokens.
    expect(screen.getByText('30 s · 1,000 tokens · $0.003')).toBeTruthy()
  })

  it('adds the cache hit rate when the provider reported it, and a dash without prices', () => {
    useAppStore.setState({ models: [glm(null)] })
    render(<TurnFooter turn={turn({ cache_reported: true, usage: { prompt_tokens: 900, completion_tokens: 100, cached_tokens: 450 } })} projectId="demo" />)
    expect(screen.getByText('30 s · 1,000 tokens · 50% cached · —')).toBeTruthy()
  })

  it('says that a turn failed, or that the user stopped it', () => {
    const { unmount } = render(<TurnFooter turn={turn({ status: 'failed', reason: 'budget used up' })} projectId="demo" />)
    expect(screen.getByText('Failed after 30 s: budget used up · 1,000 tokens · $0.003')).toBeTruthy()
    unmount()
    render(<TurnFooter turn={turn({ status: 'cancelled' })} projectId="demo" />)
    expect(screen.getByText('Stopped after 30 s · 1,000 tokens · $0.003')).toBeTruthy()
  })

  it('Undo this turn reverts the turn', async () => {
    const undo = vi.spyOn(api, 'undoTurn').mockResolvedValue({
      project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_declared: [] },
    } as unknown as Awaited<ReturnType<typeof api.undoTurn>>)
    render(<TurnFooter turn={turn()} projectId="demo" />)
    fireEvent.click(await screen.findByRole('button', { name: 'Undo this turn' }))
    expect(undo).toHaveBeenCalledWith('demo', 't1', false)
  })

  it('Copy copies the replies of the turn', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    render(<TurnFooter turn={turn()} projectId="demo" />)
    fireEvent.click(screen.getByRole('button', { name: 'Copy the reply' }))
    await waitFor(() => expect(writeText).toHaveBeenCalledWith('First part.\n\nSecond part.'))
    vi.unstubAllGlobals()
  })
})

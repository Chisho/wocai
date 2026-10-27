import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { TurnView } from '../api/assistantTypes'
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
  reason: null,
  model: 'claude-sonnet-4.5',
  steps: [],
  ...overrides,
})

beforeEach(() => {
  useCanvasStore.getState().reset()
  vi.spyOn(api, 'turnRange').mockResolvedValue({ undoable: true, count: 1, later: 0, undone: false })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('TurnFooter', () => {
  it('gives the time of the turn only', () => {
    render(<TurnFooter turn={turn()} projectId="demo" />)
    expect(screen.getByTestId('turn-footer').querySelector('.wc-turn-summary')?.textContent).toBe('30 s')
  })

  it('says that a turn failed, or that the user stopped it, with the time only', () => {
    const { unmount } = render(<TurnFooter turn={turn({ status: 'failed', reason: 'Copilot CLI is not logged in.' })} projectId="demo" />)
    expect(screen.getByText('Failed after 30 s: Copilot CLI is not logged in.')).toBeTruthy()
    unmount()
    render(<TurnFooter turn={turn({ status: 'cancelled' })} projectId="demo" />)
    expect(screen.getByText('Stopped after 30 s')).toBeTruthy()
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

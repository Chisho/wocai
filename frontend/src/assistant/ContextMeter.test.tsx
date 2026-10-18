import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import type { TurnView } from '../api/assistantTypes'
import type { ModelView } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useAssistantStore } from '../store/assistantStore'
import { useUserStore } from '../store/userStore'
import { ContextMeter } from './ContextMeter'
import { AMBER_SHARE, meterState } from './meter'

describe('meterState (R6)', () => {
  it('shows nothing before the first turn, or when no call reported usage', () => {
    expect(meterState(null, 128_000)).toEqual({ kind: 'none' })
  })

  it('shows the token count only when the model has no context window', () => {
    expect(meterState(12_000, null)).toEqual({ kind: 'count', tokens: 12_000 })
    expect(meterState(12_000, 0)).toEqual({ kind: 'count', tokens: 12_000 })
  })

  it('shows the share of the context window, amber from 80 %', () => {
    expect(meterState(64_000, 128_000)).toEqual({ kind: 'share', tokens: 64_000, share: 0.5, amber: false })
    expect(meterState(102_400, 128_000)).toEqual({ kind: 'share', tokens: 102_400, share: AMBER_SHARE, amber: true })
    expect(meterState(200_000, 128_000)).toMatchObject({ amber: true })
  })
})

const model = (label: string, context_window: number | null): ModelView =>
  ({ label, base_url: 'https://x', model: label, key_set: true, key_file: null, temperature: 0, max_tokens: 1, context_window, prices: null }) as ModelView

const lastTurn = (modelLabel: string | null): TurnView => ({
  turn_id: 't1',
  project: 'demo',
  status: 'finished',
  created_at: '2026-10-01T10:00:00Z',
  finished_at: '2026-10-01T10:00:30Z',
  requested_by: { kind: 'user', id: 'local' },
  user_text: 'hi',
  attachments: [],
  reply_text: null,
  messages: [],
  changes: [],
  changelog: '',
  usage: { prompt_tokens: 50_000, completion_tokens: 10, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  compactions: [],
  iterations: 1,
  reason: null,
  model: modelLabel,
  context_tokens: 50_000,
  steps: [],
})

beforeEach(() => {
  useAppStore.setState({ models: [model('small', 100_000), model('big', 200_000)] })
  useUserStore.setState({
    settings: { version: 1, appearance: { theme: 'auto', accent: 'blue', text_size: 'default' }, assistant_model: 'big', pins: [] },
  })
})

afterEach(() => cleanup())

describe('ContextMeter (D4)', () => {
  it('measures against the window of the last turn\'s model, and names it when it is not the chosen one', () => {
    useAssistantStore.setState({ turns: { t1: lastTurn('small') }, seq: 1 })
    render(<ContextMeter />)
    const meter = screen.getByRole('img')
    expect(meter.textContent).toBe('50%')
    expect(meter.getAttribute('title')).toContain('50,000 of 100,000 tokens in the last request (model small)')
  })

  it('keeps the last turn that has a count while the next turn has none yet', () => {
    useAssistantStore.setState({
      turns: { t1: lastTurn('big'), t2: { ...lastTurn('big'), turn_id: 't2', status: 'running', context_tokens: null } },
      seq: 2,
    })
    render(<ContextMeter />)
    expect(screen.getByRole('img').textContent).toBe('25%')
  })

  it('does not name the model when it is the chosen one', () => {
    useAssistantStore.setState({ turns: { t1: lastTurn('big') }, seq: 1 })
    render(<ContextMeter />)
    const meter = screen.getByRole('img')
    expect(meter.textContent).toBe('25%')
    expect(meter.getAttribute('title')).not.toContain('(model')
  })

  it('adds "Compacted 2× in this turn" to the tooltip, and nothing at 0', () => {
    const record = {
      iteration: 3, trigger: 'estimate', messages: 20, span_tokens: 5_000, summary_tokens: 900,
      usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 }, usage_reported: true, cache_reported: false,
      outcome: 'done', failure: null,
    } as const
    const failed = { ...record, outcome: 'failed', failure: 'cut' } as const
    useAssistantStore.setState({ turns: { t1: { ...lastTurn('big'), compactions: [record, record, failed] } }, seq: 1 })
    const { unmount } = render(<ContextMeter />)
    expect(screen.getByRole('img').getAttribute('title')).toContain(' · Compacted 2× in this turn')
    unmount()
    useAssistantStore.setState({ turns: { t1: { ...lastTurn('big'), compactions: [failed] } }, seq: 1 })
    render(<ContextMeter />)
    expect(screen.getByRole('img').getAttribute('title')).not.toContain('Compacted')
  })
})

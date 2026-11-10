import { beforeEach, describe, expect, it } from 'vitest'

import { keptSteps, liveTurn, orderedTurns, useAssistantStore } from './assistantStore'
import type { TurnView } from '../api/assistantTypes'
import type { WsEvent } from '../api/types'

const turn = (overrides: Partial<TurnView> & { turn_id: string }): TurnView => ({
  project: 'demo',
  status: 'finished',
  created_at: '2026-09-16T10:00:00Z',
  finished_at: '2026-09-16T10:00:30Z',
  requested_by: { kind: 'user', id: 'local' },
  model: 'fake-assistant',
  user_text: 'add an agent',
  attachments: [],
  reply_text: 'done',
  messages: ['done'],
  changes: [],
  changelog: 'no changes',
  reason: null,
  steps: [],
  ...overrides,
})

const frame = (payload: TurnView, seq: number): WsEvent => ({
  type: 'assistant.changed',
  seq,
  payload,
  author: { kind: 'assistant', id: payload.turn_id },
})

/** Seeds the store the way a socket session leaves it: these turns, and
 *  `seq` as the high-water mark. */
function seedTurns(turns: TurnView[], seq = 0) {
  useAssistantStore.setState({ turns: Object.fromEntries(turns.map((t) => [t.turn_id, t])), seq })
}

beforeEach(() => useAssistantStore.getState().resetTurns())

describe('assistantStore', () => {
  it('orders turns by creation time', () => {
    seedTurns(
      [turn({ turn_id: 't2', created_at: '2026-09-16T10:05:00Z' }), turn({ turn_id: 't1' })],
      3,
    )
    expect(orderedTurns(useAssistantStore.getState().turns).map((t) => t.turn_id)).toEqual(['t1', 't2'])
  })

  it('says when a frame ends a turn, and only then', () => {
    seedTurns([turn({ turn_id: 't1', status: 'running' })], 1)
    const store = useAssistantStore.getState()
    expect(store.applyAssistantEvent(frame(turn({ turn_id: 't1', status: 'running' }), 2))).toBe(false)
    expect(store.applyAssistantEvent(frame(turn({ turn_id: 't1', status: 'cancelled' }), 3))).toBe(true)
    // A later frame of the turn that already ended, and a stale frame, end nothing.
    expect(store.applyAssistantEvent(frame(turn({ turn_id: 't1', status: 'cancelled' }), 4))).toBe(false)
    expect(store.applyAssistantEvent(frame(turn({ turn_id: 't2' }), 4))).toBe(false)
  })

  it('ignores a frame whose seq is not newer', () => {
    seedTurns([turn({ turn_id: 't1', status: 'running' })], 5)
    useAssistantStore.getState().applyAssistantEvent(frame(turn({ turn_id: 't1' }), 4))
    expect(useAssistantStore.getState().turns.t1.status).toBe('running')
  })

  it('applies a newer frame, replacing the whole turn', () => {
    seedTurns([turn({ turn_id: 't1', status: 'running' })], 5)
    const later = turn({ turn_id: 't1', steps: [{ kind: 'reply', text: 'hi', tool: null, is_error: false }] })
    useAssistantStore.getState().applyAssistantEvent(frame(later, 6))
    expect(useAssistantStore.getState().turns.t1.status).toBe('finished')
    expect(useAssistantStore.getState().turns.t1.steps).toHaveLength(1)
  })

  it('a resync clears the high-water mark', () => {
    seedTurns([turn({ turn_id: 't1' })], 40)
    useAssistantStore.getState().resyncTurns([turn({ turn_id: 't1' })], false)
    expect(useAssistantStore.getState().seq).toBe(0)
    useAssistantStore.getState().applyAssistantEvent(frame(turn({ turn_id: 't2' }), 1))
    expect(Object.keys(useAssistantStore.getState().turns).sort()).toEqual(['t1', 't2'])
  })

  it('a resync records whether an older page remains', () => {
    useAssistantStore.getState().resyncTurns([turn({ turn_id: 't1' })], true)
    expect(useAssistantStore.getState().hasMore).toBe(true)
    useAssistantStore.getState().resyncTurns([turn({ turn_id: 't1' })], false)
    expect(useAssistantStore.getState().hasMore).toBe(false)
  })

  it('keeps every reply through replace, a socket frame and a resync', () => {
    seedTurns([turn({ turn_id: 't1', messages: ['first'] })], 1)
    expect(useAssistantStore.getState().turns.t1.messages).toEqual(['first'])
    useAssistantStore.getState().applyAssistantEvent(
      frame(turn({ turn_id: 't1', messages: ['first', 'second'] }), 2),
    )
    expect(useAssistantStore.getState().turns.t1.messages).toEqual(['first', 'second'])
    useAssistantStore.getState().resyncTurns([turn({ turn_id: 't1', messages: ['first', 'second'] })], false)
    expect(useAssistantStore.getState().turns.t1.messages).toEqual(['first', 'second'])
  })

  const step = { kind: 'reply', text: 'working on it', tool: null, is_error: false } as const

  it('keptSteps keeps the client copy of a turn that it saw end', () => {
    const previous = turn({ turn_id: 't1', status: 'finished', steps: [step] })
    expect(keptSteps(previous, turn({ turn_id: 't1', status: 'finished', steps: [] }))).toEqual([step])
  })

  it('keptSteps drops the client copy of a turn that ended while the client was away', () => {
    const previous = turn({ turn_id: 't1', status: 'running', steps: [step] })
    expect(keptSteps(previous, turn({ turn_id: 't1', status: 'finished', steps: [] }))).toEqual([])
  })

  it('keptSteps takes the live steps of the server for a running turn', () => {
    const previous = turn({ turn_id: 't1', status: 'running', steps: [step] })
    const live = { ...step, text: 'still working' }
    expect(keptSteps(previous, turn({ turn_id: 't1', status: 'running', steps: [step, live] }))).toEqual([step, live])
  })

  it('a resync keeps the steps of a turn the client saw end', () => {
    seedTurns([turn({ turn_id: 't1', status: 'failed', steps: [step] })], 7)
    useAssistantStore.getState().resyncTurns([turn({ turn_id: 't1', status: 'failed', steps: [] })], false)
    expect(useAssistantStore.getState().turns.t1.steps).toHaveLength(1)
  })

  it('a resync drops the stale steps of a turn that ended without the client', () => {
    seedTurns([turn({ turn_id: 't1', status: 'running', steps: [step] })], 7)
    useAssistantStore.getState().resyncTurns([turn({ turn_id: 't1', status: 'finished', steps: [] })], false)
    expect(useAssistantStore.getState().turns.t1.steps).toEqual([])
  })

  it('takes the page\'s has_more on the first resync of an empty store', () => {
    expect(useAssistantStore.getState().turns).toEqual({})
    useAssistantStore.getState().resyncTurns([turn({ turn_id: 't1' })], true)
    expect(useAssistantStore.getState().hasMore).toBe(true)
  })

  it('keeps older turns loaded via loadOlder across a reconnect\'s resync', () => {
    seedTurns([turn({ turn_id: 't2', created_at: '2026-09-16T10:05:00Z' })], 3)
    useAssistantStore.getState().loadOlder([turn({ turn_id: 't1', created_at: '2026-09-16T10:00:00Z' })], true)
    // A reconnect's resync only ever re-reads the newest page (t2 here) —
    // t1 must survive it.
    useAssistantStore.getState().resyncTurns([turn({ turn_id: 't2', created_at: '2026-09-16T10:05:00Z' })], true)
    expect(orderedTurns(useAssistantStore.getState().turns).map((t) => t.turn_id)).toEqual(['t1', 't2'])
  })

  it('keeps hasMore false once loadOlder reached the true beginning, despite what the resync page alone would say', () => {
    seedTurns([turn({ turn_id: 't2', created_at: '2026-09-16T10:05:00Z' })], 3)
    // The last older page reached turn 1: nothing remains before it.
    useAssistantStore.getState().loadOlder([turn({ turn_id: 't1', created_at: '2026-09-16T10:00:00Z' })], false)
    expect(useAssistantStore.getState().hasMore).toBe(false)
    // A resync's own page always answers "does the project hold more than
    // one page" (true — t1 and t2 both exist) — but the client has already
    // paged further back than that, so its own hasMore must stand.
    useAssistantStore.getState().resyncTurns([turn({ turn_id: 't2', created_at: '2026-09-16T10:05:00Z' })], true)
    expect(useAssistantStore.getState().hasMore).toBe(false)
  })

  it('a resync overwrites a shared turn\'s persisted fields with the fresh copy, keeping steps per keptSteps', () => {
    seedTurns([turn({ turn_id: 't1', status: 'finished', changelog: 'stale', steps: [step] })], 7)
    useAssistantStore.getState().resyncTurns(
      [turn({ turn_id: 't1', status: 'finished', changelog: 'wrote files/a.md', steps: [] })],
      false,
    )
    const t1 = useAssistantStore.getState().turns.t1
    expect(t1.changelog).toBe('wrote files/a.md')
    // The client saw the turn end: keptSteps keeps the client's fuller list.
    expect(t1.steps).toHaveLength(1)
  })

  it('loadOlder prepends an older page ahead of what is already held', () => {
    seedTurns([turn({ turn_id: 't2', created_at: '2026-09-16T10:05:00Z' })], 3)
    useAssistantStore.getState().loadOlder([turn({ turn_id: 't1', created_at: '2026-09-16T10:00:00Z' })], true)
    expect(orderedTurns(useAssistantStore.getState().turns).map((t) => t.turn_id)).toEqual(['t1', 't2'])
    expect(useAssistantStore.getState().hasMore).toBe(true)
  })

  it('loadOlder never duplicates a turn id, and the newer copy wins', () => {
    seedTurns([turn({ turn_id: 't1', status: 'running' })], 3)
    useAssistantStore.getState().loadOlder([turn({ turn_id: 't1', status: 'finished' })], false)
    expect(Object.keys(useAssistantStore.getState().turns)).toEqual(['t1'])
    expect(useAssistantStore.getState().turns.t1.status).toBe('running')
  })

  it('finds the live turn', () => {
    seedTurns(
      [turn({ turn_id: 't1' }), turn({ turn_id: 't2', status: 'running', finished_at: null })],
      1,
    )
    expect(liveTurn(useAssistantStore.getState().turns)?.turn_id).toBe('t2')
  })

  it('upserts an HTTP response without touching seq', () => {
    seedTurns([], 9)
    useAssistantStore.getState().upsertTurn(turn({ turn_id: 't1', status: 'running' }))
    expect(useAssistantStore.getState().turns.t1.status).toBe('running')
    expect(useAssistantStore.getState().seq).toBe(9)
  })

  it('does not let an HTTP response regress a turn the socket already has', () => {
    seedTurns([turn({ turn_id: 't1', status: 'running' })], 9)
    // The socket already moved this turn on; a late cancel/start response
    // for the same id (e.g. cancel's transcript-copy body, steps: []) must
    // not overwrite it.
    useAssistantStore.getState().upsertTurn(turn({ turn_id: 't1', status: 'cancelled', steps: [] }))
    expect(useAssistantStore.getState().turns.t1.status).toBe('running')
  })
})

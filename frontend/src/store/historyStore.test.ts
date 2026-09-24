import { beforeEach, describe, expect, it } from 'vitest'

import { undoneIds, useHistoryStore } from './historyStore'
import type { HistoryEntryView } from '../api/historyTypes'
import type { WsEvent } from '../api/types'

const entry = (id: string, seq: number, extra: Partial<HistoryEntryView> = {}): HistoryEntryView => ({
  id, seq, at: '2026-09-16T10:00:00Z', author: { kind: 'user', id: 'local' }, command: 'WriteFile',
  summary: `wrote ${id}`, paths: [], files: [], canvas: [], reversible: true, reason: null, undo_of: [],
  skipped: [], during_runs: [], failed: null, state: 'live', ...extra,
})

const frame = (e: HistoryEntryView, seq: number): WsEvent => ({
  type: 'history.changed', seq, payload: { entry: e, cursor: { undo: e, redo: null } }, author: e.author,
})

const stateOf = (id: string) => useHistoryStore.getState().entries.find((e) => e.id === id)?.state

beforeEach(() => useHistoryStore.getState().resetHistory())

describe('historyStore', () => {
  it('prepends a new entry and takes the cursor from the frame', () => {
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h1', 1), 1))
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h2', 2), 2))
    expect(useHistoryStore.getState().entries.map((e) => e.id)).toEqual(['h2', 'h1'])
    expect(useHistoryStore.getState().cursor.undo?.id).toBe('h2')
  })
  it('takes the cursor from a frame with no entry, listing nothing new', () => {
    useHistoryStore.getState().applyHistoryEvent(frame(entry('e1', 1), 1))
    const head = entry('e1', 1)
    useHistoryStore.getState().applyHistoryEvent({
      type: 'history.changed', seq: 2, payload: { entry: null, cursor: { undo: null, redo: head } }, author: head.author,
    })
    expect(useHistoryStore.getState().entries.map((e) => e.id)).toEqual(['e1'])
    expect(useHistoryStore.getState().cursor.redo?.id).toBe('e1')
    expect(useHistoryStore.getState().seq).toBe(2)
  })

  it('marks the targets of a revert as undone', () => {
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h1', 1), 1))
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h2', 2, { command: 'Revert', undo_of: ['h1'] }), 2))
    expect(stateOf('h1')).toBe('undone')
  })
  it('makes the original live again after undo then redo', () => {
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h1', 1), 1))
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h2', 2, { command: 'Revert', undo_of: ['h1'] }), 2))
    expect(stateOf('h1')).toBe('undone')
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h3', 3, { command: 'Revert', undo_of: ['h2'] }), 3))
    expect(stateOf('h1')).toBe('live')
    expect(stateOf('h2')).toBe('undone')
    expect(stateOf('h3')).toBe('live')
  })
  it('does not list an entry twice when a frame crosses the resync', () => {
    useHistoryStore.getState().resyncHistory([entry('h1', 1)], { undo: entry('h1', 1), redo: null })
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h1', 1), 1))
    expect(useHistoryStore.getState().entries.map((e) => e.id)).toEqual(['h1'])
    expect(useHistoryStore.getState().seq).toBe(1)
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h2', 2), 2))
    expect(useHistoryStore.getState().entries.map((e) => e.id)).toEqual(['h2', 'h1'])
  })
  it('drops a stale frame and clears the mark on resync', () => {
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h1', 1), 5))
    useHistoryStore.getState().applyHistoryEvent(frame(entry('h0', 0), 4))
    expect(useHistoryStore.getState().entries).toHaveLength(1)
    useHistoryStore.getState().resyncHistory([entry('h9', 9)], { undo: null, redo: null })
    expect(useHistoryStore.getState().seq).toBe(0)
    expect(useHistoryStore.getState().entries[0].id).toBe('h9')
  })
})

describe('undoneIds', () => {
  it('follows the server rule over an undo, redo, undo chain', () => {
    const log = [
      entry('h1', 1),
      entry('h2', 2, { undo_of: ['h1'] }),
      entry('h3', 3, { undo_of: ['h2'] }),
      entry('h4', 4, { undo_of: ['h1'] }),
    ]
    expect([...undoneIds(log)].sort()).toEqual(['h1', 'h2'])
  })
})

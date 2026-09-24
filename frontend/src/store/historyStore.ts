import { create } from 'zustand'

import type { HistoryChangedPayload, HistoryCursor, HistoryEntryView } from '../api/historyTypes'
import type { WsEvent } from '../api/types'

const LIMIT = 200

/**
 * The server's `undone_ids` rule, mirrored: a later entry's `undo_of` marks
 * its targets undone, unless that later entry is itself undone since (a redo
 * names the undo, which frees what the undo had struck). Pure over the list,
 * oldest first, so `state` can be recomputed from scratch on every frame
 * instead of accumulating marks that nothing ever clears.
 */
export function undoneIds(oldestFirst: HistoryEntryView[]): Set<string> {
  const byId = new Map(oldestFirst.map((e) => [e.id, e]))
  const undone = new Set<string>()
  for (const e of oldestFirst) {
    for (const targetId of e.undo_of) {
      undone.add(targetId)
      byId.get(targetId)?.undo_of.forEach((freed) => undone.delete(freed))
    }
  }
  return undone
}

function withStates(newestFirst: HistoryEntryView[]): HistoryEntryView[] {
  const undone = undoneIds([...newestFirst].reverse())
  return newestFirst.map((e) => {
    const state = undone.has(e.id) ? 'undone' : 'live'
    return e.state === state ? e : { ...e, state }
  })
}

interface HistoryState {
  entries: HistoryEntryView[] // newest first
  cursor: HistoryCursor
  seq: number
  resetHistory: () => void
  resyncHistory: (entries: HistoryEntryView[], cursor: HistoryCursor) => void
  applyHistoryEvent: (event: WsEvent) => void
}

export const useHistoryStore = create<HistoryState>((set, get) => ({
  entries: [],
  cursor: { undo: null, redo: null },
  seq: 0,

  resetHistory: () => set({ entries: [], cursor: { undo: null, redo: null }, seq: 0 }),

  // Server truth on every socket open; clears the high-water mark for the
  // reason runStore.resyncRuns states.
  resyncHistory: (entries, cursor) => set({ entries, cursor, seq: 0 }),

  applyHistoryEvent: (event) => {
    if (event.type !== 'history.changed') return
    if (event.seq <= get().seq) return
    const { entry, cursor } = event.payload as HistoryChangedPayload
    if (!entry) {
      set({ seq: event.seq, cursor })
      return
    }
    if (get().entries.some((e) => e.id === entry.id)) {
      // A frame that crossed the GET resync: the list already holds this
      // entry, and the GET is at least as new as the frame. Only the
      // high-water mark moves.
      set({ seq: event.seq })
      return
    }
    // The list is capped, so an `undo_of` target older than the window is
    // simply not shown; the cursor (which drives the buttons) is the frame's.
    const entries = withStates([entry, ...get().entries].slice(0, LIMIT))
    set({ seq: event.seq, entries, cursor })
  },
}))

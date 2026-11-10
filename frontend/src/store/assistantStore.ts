import { create } from 'zustand'

import type { Step, TurnView } from '../api/assistantTypes'
import type { WsEvent } from '../api/types'

export type TurnsById = Record<string, TurnView>

/** Oldest first — a conversation reads top to bottom. Same string-compare
 *  reasoning as runsForAgent: UTC ISO-8601 sorts as text. */
export function orderedTurns(turns: TurnsById): TurnView[] {
  return Object.values(turns).sort((a, b) =>
    a.created_at === b.created_at
      ? a.turn_id < b.turn_id ? -1 : 1
      : a.created_at < b.created_at ? -1 : 1,
  )
}

export function liveTurn(turns: TurnsById): TurnView | undefined {
  return Object.values(turns).find((turn) => turn.status === 'running')
}

/** Whether to keep a turn's already-held `steps` across a resync. `Step` is
 *  never persisted (transcript.py): the HTTP list gives the steps of the
 *  live turn only — its live view, the newest 50 — and none for a turn
 *  that ended. So a fresh copy with steps wins, and the client keeps its own
 *  steps only for a turn that had already ended, with the same status, in
 *  its copy: then it saw every step of the turn. A turn that ended while
 *  the client was away gets the fresh — empty — list: the client's copy is
 *  stale and would undercount (D10 cause 4). */
export function keptSteps(previous: TurnView | undefined, next: TurnView): Step[] {
  if (next.steps.length > 0 || !previous) return next.steps
  return previous.status !== 'running' && previous.status === next.status ? previous.steps : next.steps
}

/** Whether `a` sorts before `b` — the same order `orderedTurns` produces. */
function isBefore(a: TurnView, b: TurnView): boolean {
  return a.created_at === b.created_at ? a.turn_id < b.turn_id : a.created_at < b.created_at
}

/** The oldest turn in a plain list — `orderedTurns` takes a `TurnsById`, and
 *  a resync's incoming page is a plain array, not yet keyed by id. */
function oldestOf(list: TurnView[]): TurnView | undefined {
  return list.reduce<TurnView | undefined>((oldest, t) => (oldest && !isBefore(t, oldest) ? oldest : t), undefined)
}

interface AssistantStoreState {
  turns: TurnsById
  seq: number
  /** Whether an older page than what `turns` holds still exists on the
   *  server (D10 Paging A8). */
  hasMore: boolean
  resetTurns: () => void
  resyncTurns: (turns: TurnView[], hasMore: boolean) => void
  loadOlder: (turns: TurnView[], hasMore: boolean) => void
  upsertTurn: (turn: TurnView) => void
  /** Applies an `assistant.changed` frame. True when the frame ended a
   *  turn: it was new, and it took the turn from running (or unknown) to
   *  another status. */
  applyAssistantEvent: (event: WsEvent) => boolean
}

export const useAssistantStore = create<AssistantStoreState>((set, get) => ({
  turns: {},
  seq: 0,
  hasMore: false,

  resetTurns: () => set({ turns: {}, seq: 0, hasMore: false }),

  // The newest page, read on every socket open — a reconnect mid-conversation
  // included, not just the first connect. Merged into whatever the store
  // already holds, never replaced outright (fix round 1): a reconnect after
  // `loadOlder` has pulled in earlier pages must not drop them, which a
  // wholesale replace would, since every resync re-reads only the newest
  // page. On an id both sides hold the fresh copy wins — server truth —
  // steps included, kept only where `keptSteps` says to (D10 cause 4). A
  // resync's `before` is always unset, so its `has_more` only ever answers
  // "does the project hold more than one page", never "has this client
  // already paged further back than that" — so it is taken only when the
  // store does not already reach further back than this page does; when it
  // does (the user paged all the way to the true beginning, say), the
  // stored value stands. Clears the high-water mark for the reason
  // runStore.resyncRuns states: a restarted backend's hub counts from 1
  // again.
  resyncTurns: (turns, hasMore) =>
    set((state) => {
      const merged: TurnsById = { ...state.turns }
      for (const turn of turns) {
        merged[turn.turn_id] = { ...turn, steps: keptSteps(state.turns[turn.turn_id], turn) }
      }
      const oldestHeld = oldestOf(Object.values(state.turns))
      const oldestInPage = oldestOf(turns)
      const alreadyReachesFurther =
        oldestHeld !== undefined && oldestInPage !== undefined && isBefore(oldestHeld, oldestInPage)
      return { turns: merged, seq: 0, hasMore: alreadyReachesFurther ? state.hasMore : hasMore }
    }),

  // An older page, prepended (D10 Paging A8): every one of these turns has
  // already ended, so there is no live `steps` to preserve. `turns` is a
  // `TurnsById`, which cannot hold a duplicate key by construction — an id
  // the client already has (a page overlap, or an `assistant.changed` frame
  // that landed meanwhile) keeps whatever it already held rather than being
  // clobbered by the older read.
  loadOlder: (turns, hasMore) =>
    set((state) => ({
      turns: { ...Object.fromEntries(turns.map((turn) => [turn.turn_id, turn])), ...state.turns },
      hasMore,
    })),

  // A no-op once the socket already has this turn: the HTTP response can
  // land after frames that already carry steps (or, for cancel, after the
  // socket's own terminal frame — the response body is the transcript copy,
  // `steps: []`), and overwriting a newer socket view with a stale one would
  // regress it. The POST response only matters before the first frame.
  upsertTurn: (turn) =>
    set((state) =>
      state.turns[turn.turn_id] ? state : { turns: { ...state.turns, [turn.turn_id]: turn } },
    ),

  applyAssistantEvent: (event) => {
    if (event.type !== 'assistant.changed') return false
    if (event.seq <= get().seq) return false
    const turn = event.payload as TurnView
    const stored = get().turns[turn.turn_id]
    set((state) => ({ seq: event.seq, turns: { ...state.turns, [turn.turn_id]: turn } }))
    return turn.status !== 'running' && (!stored || stored.status === 'running')
  },
}))

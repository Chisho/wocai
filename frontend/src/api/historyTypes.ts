import type { components } from './generated'
import type { Wire } from './wire'

// Every shape traces back to `generated.ts` (TASK-051 A3); see `wire.ts`.
export type FileOpView = Wire<components['schemas']['FileOpView']>
export type HistoryEntryView = Wire<components['schemas']['EntryView']>
export type HistoryCursor = Wire<components['schemas']['HistoryCursorView']>

/** `GET /history`: the newest entries and the cursor the buttons read. */
export type HistoryPage = Wire<components['schemas']['HistoryPage']>

/** What undo, redo and undo-turn answer with: the new canvas and the entry. */
export type RevertResponse = Wire<components['schemas']['RevertResponse']>

/** A `history.changed` frame's payload. `entry` is null only on a partial
 *  entry's own announcement path — the cursor moved, no entry to list. */
export type HistoryChangedPayload = Wire<components['schemas']['HistoryChangedPayload']>

/**
 * A refused undo/redo's `history_conflict` detail, decoded from
 * `ApiError.detail` (`JSON.parse`) — frontend-only, and not derived from
 * `generated.ts`: the envelope's `detail` field is a bare string on the
 * wire (`wocai/main.py`'s `_envelope`), so nothing in the OpenAPI schema
 * names this shape. It exists only on this one side of the wire.
 */
export interface HistoryConflict {
  target: string
  why: string
  by: string | null
}

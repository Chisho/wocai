import type { components } from './generated'
import type { Wire } from './wire'

// Phase 3 wire types. `TurnView` is what GET /assistant/turns returns and
// what every `assistant.changed` frame carries — one reader for both. Every
// shape traces back to `generated.ts` (TASK-051 A3); see `wire.ts`.

export type Change = Wire<components['schemas']['Change']>

export type StepKind = components['schemas']['Step']['kind']
export type Step = Wire<components['schemas']['Step']>

export type TurnStatus = components['schemas']['TurnView']['status']

export type TurnView = Wire<components['schemas']['TurnView']>

/** `GET .../assistant/turns`: the newest `limit` turns older than `before`
 *  (oldest first), plus whether an older page remains (D10 Paging A8). */
export type TurnPage = Wire<components['schemas']['TurnPage']>

/** `GET /history/turns/{turn}`: what undoing one Assistant turn would take. */
export type TurnRangeView = Wire<components['schemas']['TurnRangeView']>

/** The app-wide memory file's body, read and written whole (TASK-048). */
export type MemoryText = components['schemas']['MemoryText']

import type { components } from './generated'
import type { Wire } from './wire'

// Every shape below traces back to `generated.ts` (TASK-051 A3) — nothing
// here is a hand-copied duplicate of a backend model. `Wire<T>` is explained
// in `wire.ts`; it is skipped for shapes that already come out fully
// required (`EdgeView`, `Position`).
export type NodeType = components['schemas']['NodeView']['type']
export type EdgeType = components['schemas']['EdgeView']['type']

export type XY = components['schemas']['Position']

export type NodeView = Wire<components['schemas']['NodeView']>
export type EdgeView = components['schemas']['EdgeView']
export type ProjectView = Wire<components['schemas']['ProjectView']>
export type MutationResponse = Wire<components['schemas']['MutationResponse']>
export type FileContent = components['schemas']['FileContent']

/** `GET /projects`, and the `{id}` a create or rename answers with. */
export type ProjectListView = components['schemas']['ProjectListView']
export type ProjectIdView = components['schemas']['ProjectIdView']

/** `GET /projects/{p}/dir`: one folder's entries, project-relative. */
export type DirListing = components['schemas']['DirListing']

/** A `file.changed` frame's payload: the project-relative path written. */
export type FileChangedPayload = components['schemas']['FileChangedPayload']

/** Who made a change (SPEC's team-readiness seam). Shared by `WsEvent`,
 *  every wire view that carries one, and `history/format.ts`'s label. */
export type Author = components['schemas']['Author']

/** The project's Python environment (Phase 8C): its state, the live sync's
 *  mode, the two requirements files and the sync logs, newest first. */
export type EnvironmentView = Wire<components['schemas']['EnvironmentView']>
export type EnvState = EnvironmentView['state']
export type EnvLogInfo = Wire<components['schemas']['EnvLogInfo']>

/** An `environment.line` frame's payload: one line of a live sync's log. */
export type EnvironmentLinePayload = components['schemas']['EnvironmentLinePayload']

/**
 * The envelope every WebSocket frame arrives in. Frontend-only, not a
 * `Wire<components["schemas"]["WsEvent"]>` alias: the backend's `WsEvent`
 * schema types `type` as a bare `string` and `payload` as a loose
 * `{[key: string]: unknown}` — it is built by hand in `EventHub.broadcast`,
 * not from a model, so the schema cannot name the closed set of event names
 * or which payload shape goes with which (see `wocai/api/schema.py`). Each
 * store narrows `payload` itself once it has switched on `type`.
 */
export interface WsEvent {
  type:
    | 'canvas.changed'
    | 'file.changed'
    | 'project.deleted'
    | 'run.changed'
    | 'assistant.changed'
    | 'history.changed'
    | 'environment.changed'
    | 'environment.line'
  seq: number
  payload: unknown
  author: Author
}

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
export type SavedCopy = Wire<components['schemas']['SavedCopy']>
export type FileContent = components['schemas']['FileContent']

/** `POST /projects/{p}/export` (Pass 5): the facts about the zip the server
 *  made, and the single-use token that downloads it. */
export type ProjectExportView = components['schemas']['ProjectExportView']

/** `POST /project-imports` (Pass 5): the id of the new project, and the
 *  model of each agent in it. The names come from the sender's zip. */
export type ProjectImportView = components['schemas']['ProjectImportView']
export type ImportedAgentView = components['schemas']['ImportedAgentView']

/** `GET /projects`: each project with its status and its last change
 *  (Phase 9, R14), and the `{id}` a create or rename answers with. */
export type ProjectListView = Wire<components['schemas']['ProjectListView']>
export type ProjectSummary = Wire<components['schemas']['ProjectSummary']>
export type ProjectStatus = Wire<components['schemas']['ProjectStatus']>
export type ProjectIdView = components['schemas']['ProjectIdView']

/** `GET /projects/{p}/listing` (Phase 9): the visible entries of one folder.
 *  A store-owned path never shows (R13). */
export type ListingEntry = Wire<components['schemas']['ListingEntry']>
export type FolderListing = Wire<components['schemas']['FolderListing']>

/** `GET /projects/{p}/index`: every file under one root, sorted, capped. */
export type FileIndex = components['schemas']['FileIndex']

/** `GET /projects/{p}/file/range`: a part of a text file. `offset` and
 *  `end` are the bytes where `text` starts and ends; `size` is the size of
 *  the file now. */
export type FileRange = components['schemas']['FileRange']

/** `POST /projects/{p}/import`: files of another project of the user. */
export type ImportFromProjectBody = components['schemas']['ImportFromProjectBody']

/** One file of an import from this computer: the file, and its path in the
 *  target folder (`a.csv`, or `notes/sub/a.md` from a dropped folder). */
export interface ImportUpload {
  file: File
  path: string
}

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

/** A `project.status` frame (Phase 9, R14): the status and the last change
 *  of one project of the user. */
export interface ProjectStatusPayload {
  project: string
  status: ProjectStatus
  changed_at: string | null
}

/**
 * The envelope every WebSocket frame arrives in. Frontend-only, not a
 * `Wire<components["schemas"]["WsEvent"]>` alias: the backend's `WsEvent`
 * schema types `type` as a bare `string` and `payload` as a loose
 * `{[key: string]: unknown}` — it is built by hand in `EventHub.broadcast`,
 * not from a model, so the schema cannot name the closed set of event names
 * or which payload shape goes with which (see `wocai/api/schema.py`). Each
 * store narrows `payload` itself once it has switched on `type`.
 * `project.status` comes on the user socket only (`connectUserSocket`),
 * never on a project socket.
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
    | 'project.status'
  seq: number
  payload: unknown
  author: Author
}

import type {
  EdgeType,
  EnvironmentView,
  FileContent,
  FileIndex,
  FileRange,
  FolderListing,
  ImportFromProjectBody,
  ImportUpload,
  MutationResponse,
  ProjectExportView,
  ProjectIdView,
  ProjectImportView,
  ProjectListView,
  ProjectView,
  SavedCopy,
  XY,
} from './types'
import type {
  AgentSettingsView,
  AppSettings,
  ModelListView,
  ModelPayload,
  ModelView,
  RunListView,
  RunView,
  RuntimeView,
  StageRunPlan,
  TestConnectionResult,
} from './runTypes'
import type { MemoryText, TurnPage, TurnRangeView, TurnView } from './assistantTypes'
import type { HistoryPage, RevertResponse } from './historyTypes'
import type { LayoutView, ProjectLayout, UserSettings, UserSettingsPatch } from './userTypes'

/**
 * The one shape every failed call surfaces (D13a/B3, TASK-051b): a non-2xx
 * response, a body that will not parse, and a dropped connection all become
 * this, never a raw `Response` or a `SyntaxError`. `toastStore` is the one
 * place that renders `message`; a screen that still needs the code (a 409
 * `model_in_use` names the agents still referencing the model, SPEC §8) or
 * the detail reads those fields itself instead of showing its own string.
 */
export class ApiError extends Error {
  /** 0 for a network failure — there was no response to carry a status. */
  readonly status: number
  readonly code: string

  /**
   * The error envelope's third field. Null for every failure the server
   * does not detail, and for a fallback or network failure, which have no
   * envelope at all.
   */
  readonly detail: string | null

  // Written out longhand rather than as a TypeScript parameter property:
  // parameter properties emit runtime code, which the Vite scaffold's
  // `erasableSyntaxOnly` default forbids. Keeping the scaffold's defaults
  // intact matters more than saving three lines here.
  constructor(status: number, code: string, message: string, detail: string | null = null) {
    super(message)
    this.status = status
    this.code = code
    this.detail = detail
  }
}

/**
 * The envelope every route that can fail returns: `_envelope` in
 * `wocai/main.py`, or a handler that raises `PathError`. A response this
 * loose does not match it — a proxy's own error page, FastAPI's own
 * validation-error shape (`{"detail": [...]}`) for a request the client
 * mis-shaped, a dropped backend — and falls back to a code built from the
 * bare status, so a screen still gets something to show.
 */
function toError(status: number, statusText: string, body: unknown): ApiError {
  const envelope = (
    body as { error?: { code?: string; message?: string; detail?: string | null } } | null
  )?.error
  if (envelope?.code && envelope?.message) {
    return new ApiError(status, envelope.code, envelope.message, envelope.detail ?? null)
  }
  return new ApiError(status, `http_${status}`, validationMessage(body) ?? statusText)
}

/** The `msg` of the first error in FastAPI's validation shape, or null. A
 *  rule that the server checks across fields (the compaction trigger against
 *  the masking trigger) names the fields in this text, so a screen shows the
 *  rule and not "Unprocessable Entity". */
function validationMessage(body: unknown): string | null {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (!Array.isArray(detail)) return null
  const msg = (detail[0] as { msg?: unknown } | undefined)?.msg
  return typeof msg === 'string' && msg !== '' ? msg : null
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, {
      headers: init?.body instanceof FormData ? undefined : { 'Content-Type': 'application/json' },
      ...init,
    })
  } catch (cause) {
    // fetch() rejects before any response exists: the backend is down, the
    // request was aborted, DNS failed. Without this the "callers only ever see
    // an ApiError" guarantee is false in exactly the case that matters most —
    // an outage, which is when the UI most needs to say something useful.
    throw new ApiError(0, 'network', cause instanceof Error ? cause.message : 'Network request failed')
  }
  if (response.status === 204) return undefined as T

  let body: unknown = null
  let parsed = true
  try {
    body = await response.json()
  } catch {
    parsed = false
  }

  if (!response.ok) throw toError(response.status, response.statusText, parsed ? body : null)
  if (!parsed) {
    // A 2xx with a body that is not JSON at all — never happens against this
    // API today, but callers must always be able to catch an ApiError, never
    // a raw SyntaxError from the parse.
    throw new ApiError(response.status, `http_${response.status}`, response.statusText)
  }
  return body as T
}

const json = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) })

/**
 * One URL path segment: a project, agent, stage folder, run, turn, node or
 * edge id, or a model label. Every one is encoded — an id is a slug today,
 * but a `#` or `?` left raw would cut the URL short and a `%` would be read
 * as an escape. A value that can hold a `/` never goes in a segment at all
 * (Starlette decodes `%2F` before it routes): a file path travels in the
 * query, an Output id in the body.
 */
const seg = encodeURIComponent

/** The most bytes one range read gives (the server's `RANGE_MAX_BYTES`). */
export const RANGE_MAX_BYTES = 262_144

/** The most bytes the body of `POST /project-imports` can have (the server's
 *  import cap of 1 GiB plus 8 MiB, 1,032 MiB): a larger file is refused before the
 *  upload. The server is the authority. */
export const PROJECT_IMPORT_BODY_MAX = 1_082_130_432

/**
 * A raster image's bytes (D8's raw-file route): the one call in this module
 * whose success response is not JSON, so it cannot reuse `request<T>`. The
 * error envelope on a non-2xx response still is, so a 413 (too large) or a
 * 415 (not one of the four served types) surfaces the same `ApiError` every
 * other failed call does — the window it fails inside reads `.status`.
 */
async function requestBlob(path: string): Promise<Blob> {
  let response: Response
  try {
    response = await fetch(path)
  } catch (cause) {
    throw new ApiError(0, 'network', cause instanceof Error ? cause.message : 'Network request failed')
  }
  if (!response.ok) {
    let body: unknown = null
    try {
      body = await response.json()
    } catch {
      body = null
    }
    throw toError(response.status, response.statusText, body)
  }
  return response.blob()
}

export const api = {
  listProjects: () => request<ProjectListView>('/api/projects'),
  createProject: (name: string) => request<ProjectIdView>('/api/projects', json({ name })),
  getProject: (id: string) => request<ProjectView>(`/api/projects/${seg(id)}`),
  renameProject: (id: string, name: string) =>
    request<ProjectIdView>(`/api/projects/${seg(id)}`, { method: 'PATCH', body: JSON.stringify({ name }) }),
  deleteProject: (id: string) => request<void>(`/api/projects/${seg(id)}`, { method: 'DELETE' }),
  exportProject: (id: string) => request<ProjectExportView>(`/api/projects/${seg(id)}/export`, { method: 'POST' }),
  // The download is a same-origin navigation (`<a href download>`), not a
  // `fetch`: the browser then sends `Sec-Fetch-Site: same-origin` and saves
  // the zip itself. The token is single use.
  exportUrl: (token: string) => `/api/exports/${seg(token)}`,
  discardExport: (token: string) => request<void>(`/api/exports/${seg(token)}`, { method: 'DELETE' }),
  // `signal` ends a call that never answers (a stalled upload): the user stops it.
  importProject: (file: File, signal?: AbortSignal) => {
    const form = new FormData()
    form.append('upload', file, file.name)
    return request<ProjectImportView>('/api/project-imports', { method: 'POST', body: form, signal })
  },

  listModels: () => request<ModelListView>('/api/config/models'),
  createModel: (payload: ModelPayload) => request<ModelView>('/api/config/models', json(payload)),
  updateModel: (label: string, payload: ModelPayload) =>
    request<ModelView>(`/api/config/models/${seg(label)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  // `replacement` is what SPEC §8's "deleting a model in use prompts for a
  // replacement" resolves to: the same DELETE, retried once the user has
  // chosen which model the affected agents get instead.
  deleteModel: (label: string, replacement?: string) =>
    request<void>(
      `/api/config/models/${seg(label)}` +
        (replacement ? `?replacement=${encodeURIComponent(replacement)}` : ''),
      { method: 'DELETE' },
    ),
  testModel: (label: string) =>
    request<TestConnectionResult>(`/api/config/models/${seg(label)}/test`, {
      method: 'POST',
    }),
  getAppSettings: () => request<AppSettings>('/api/config/app'),
  getRuntime: () => request<RuntimeView>('/api/runtime'),
  saveAppSettings: (settings: AppSettings) =>
    request<AppSettings>('/api/config/app', { method: 'PUT', body: JSON.stringify(settings) }),

  createAgent: (p: string, name: string, position: XY) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/agents`, json({ name, position })),
  deleteAgent: (p: string, agent: string) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/agents/${seg(agent)}`, { method: 'DELETE' }),
  createStage: (p: string, agent: string, name: string, after?: number, atFront = false) =>
    request<MutationResponse>(
      `/api/projects/${seg(p)}/agents/${seg(agent)}/stages`,
      json({ name, after: after ?? null, at_front: atFront }),
    ),
  reorderStages: (p: string, agent: string, order: string[]) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/agents/${seg(agent)}/stages/reorder`, json({ order })),
  deleteStage: (p: string, agent: string, folder: string) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/agents/${seg(agent)}/stages/${seg(folder)}`, { method: 'DELETE' }),
  createScript: (p: string, owner: string, name: string, position: XY) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/scripts`, json({ owner, name, position })),

  readFile: (p: string, path: string) =>
    request<FileContent>(`/api/projects/${seg(p)}/file?path=${encodeURIComponent(path)}`),
  // `baseSha` is D8a's stale-save guard: omitted, the write proceeds
  // unconditionally (an ordinary overwrite, or the Assistant's/the runtime's
  // own writes, which never send one); given and stale, the server refuses
  // with `write_conflict` and writes nothing.
  writeFile: (p: string, path: string, text: string, baseSha?: string | null) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/file?path=${encodeURIComponent(path)}`, {
      method: 'PUT',
      body: JSON.stringify({ text, base_sha: baseSha ?? null }),
    }),
  // A raster image for a file window (D8): the route sniffs the bytes and
  // refuses (415) anything that isn't one of the four served types, or a
  // file over its size cap (413) — both surface as an `ApiError` the window
  // shows inline rather than through the toast (D13a).
  readRaw: (p: string, path: string) => requestBlob(`/api/projects/${seg(p)}/raw?path=${encodeURIComponent(path)}`),
  /** The URL of a raster image for an `<img>` (R10). `version` is the
   *  file's `modified_at`: a new version is a new URL, so the browser keeps
   *  a thumbnail for 5 minutes and never shows an old one. */
  rawUrl: (p: string, path: string, version: string) =>
    `/api/projects/${seg(p)}/raw?path=${encodeURIComponent(path)}&v=${encodeURIComponent(version)}`,
  listFolder: (p: string, path: string) =>
    request<FolderListing>(`/api/projects/${seg(p)}/listing?path=${encodeURIComponent(path)}`),
  /** `root` is `files`, `agents` or `environment`. */
  fileIndex: (p: string, root: string) => request<FileIndex>(`/api/projects/${seg(p)}/index?root=${encodeURIComponent(root)}`),
  /** A negative `offset` reads the last `-offset` bytes. */
  readRange: (p: string, path: string, offset: number, length: number = RANGE_MAX_BYTES) =>
    request<FileRange>(`/api/projects/${seg(p)}/file/range?path=${encodeURIComponent(path)}&offset=${offset}&length=${length}`),
  /**
   * Files from this computer (R9). `into` is the target folder (`files` by
   * default). `place` is a canvas drop: the server makes one Input node for
   * each file, from that point. An import from the Files panel sends no
   * `place` and makes no node. Each upload's file name carries its path in
   * the target folder, so a dropped folder keeps its structure.
   */
  importFiles: (p: string, uploads: ImportUpload[], options: { into?: string; place?: XY } = {}) => {
    const form = new FormData()
    form.append('into', options.into ?? 'files')
    if (options.place) {
      form.append('x', String(options.place.x))
      form.append('y', String(options.place.y))
    }
    uploads.forEach(({ file, path }) => form.append('uploads', file, path))
    return request<MutationResponse>(`/api/projects/${seg(p)}/files`, { method: 'POST', body: form })
  },
  importFromProject: (p: string, body: ImportFromProjectBody) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/import`, json(body)),
  moveFile: (p: string, path: string, to: string) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/move`, json({ path, to })),
  saveCopy: (p: string, path: string, stamp: string) =>
    request<SavedCopy>(`/api/projects/${seg(p)}/copy`, json({ path, stamp })),
  deleteFile: (p: string, path: string) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/file?path=${encodeURIComponent(path)}`, { method: 'DELETE' }),

  placeFile: (p: string, path: string, position: XY) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/nodes`, json({ path, position })),
  patchNode: (p: string, node: string, patch: { position?: XY; path?: string }) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/nodes/${seg(node)}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  removeNode: (p: string, node: string, deleteBacking = false) =>
    request<MutationResponse>(
      `/api/projects/${seg(p)}/nodes/${seg(node)}?delete_backing=${deleteBacking}`,
      { method: 'DELETE' },
    ),
  getAgentSettings: (p: string, agent: string) =>
    request<AgentSettingsView>(`/api/projects/${seg(p)}/agents/${seg(agent)}/settings`),
  // Partial (D2): the backend merges only the fields the body carries into
  // `agent.json` — a caller sends `{ outputs: [...] }` alone to edit just the
  // template, `{ model }` alone to change only the model, and so on.
  updateAgentSettings: (p: string, agent: string, patch: Partial<AgentSettingsView>) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/agents/${seg(agent)}/settings`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),

  startRun: (p: string, agent: string) =>
    request<RunView>(`/api/projects/${seg(p)}/agents/${seg(agent)}/runs`, { method: 'POST' }),
  listAgentRuns: (p: string, agent: string) =>
    request<RunListView>(`/api/projects/${seg(p)}/agents/${seg(agent)}/runs`),
  // Every agent's runs at once: what the monitor shows, and what a reconnect
  // re-reads. One call, because a resync must not fan out over the agent list.
  listRuns: (p: string) => request<RunListView>(`/api/projects/${seg(p)}/runs`),
  getRun: (p: string, agent: string, runId: string) =>
    request<RunView>(`/api/projects/${seg(p)}/agents/${seg(agent)}/runs/${seg(runId)}`),
  resumeRun: (p: string, agent: string, runId: string) =>
    request<RunView>(`/api/projects/${seg(p)}/agents/${seg(agent)}/runs/${seg(runId)}/resume`, { method: 'POST' }),
  cancelRun: (p: string, agent: string, runId: string) =>
    request<RunView>(`/api/projects/${seg(p)}/agents/${seg(agent)}/runs/${seg(runId)}/cancel`, { method: 'POST' }),
  // A script of the agent run as a run of its own (Phase 8C): `path` is a
  // `.py` file under `agents/<agent>/`, project-relative; `args` are given
  // to the script as they are.
  startScriptRun: (p: string, agent: string, path: string, args: string[]) =>
    request<RunView>(`/api/projects/${seg(p)}/agents/${seg(agent)}/script-runs`, json({ path, args })),
  // One stage of the agent run alone (Pass 8): `stage` is its folder name.
  // The earlier stages' results come from the newest run that has them all.
  startStageRun: (p: string, agent: string, stage: string) =>
    request<RunView>(`/api/projects/${seg(p)}/agents/${seg(agent)}/stage-runs`, json({ stage })),
  // What that start would use, or why it cannot start: a refusal is in the
  // body (200); only a missing project is an error.
  getStageRunPlan: (p: string, agent: string, stage: string) =>
    request<StageRunPlan>(
      `/api/projects/${seg(p)}/agents/${seg(agent)}/stage-runs/plan?stage=${encodeURIComponent(stage)}`,
    ),
  deleteRun: (p: string, agent: string, runId: string) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/agents/${seg(agent)}/runs/${seg(runId)}`, {
      method: 'DELETE',
    }),

  // No `before` is also the resync read: the newest page (default/max limit
  // 50). `before` pages back — pass the oldest turn_id already held.
  listTurns: (p: string, before?: string, limit?: number) => {
    const params = new URLSearchParams()
    if (before) params.set('before', before)
    if (limit) params.set('limit', String(limit))
    const qs = params.toString()
    return request<TurnPage>(`/api/projects/${seg(p)}/assistant/turns${qs ? `?${qs}` : ''}`)
  },
  // `attachments` (D11): project-relative paths, already validated to exist
  // by the caller (an upload, or a path the composer already knows about) —
  // the server re-validates and names the offending one on a 4xx.
  startTurn: (p: string, text: string, attachments: string[] = []) =>
    request<TurnView>(`/api/projects/${seg(p)}/assistant/turns`, json({ text, attachments })),
  cancelTurn: (p: string, turnId: string) =>
    request<TurnView>(`/api/projects/${seg(p)}/assistant/turns/${seg(turnId)}/cancel`, { method: 'POST' }),

  // The project environment (Phase 8C). A sync answers at once with the
  // `syncing` view; its log lines and its end come as `environment.line`
  // and `environment.changed` frames. `update` moves every pin to the
  // newest allowed version.
  getEnvironment: (p: string) => request<EnvironmentView>(`/api/projects/${seg(p)}/environment`),
  syncEnvironment: (p: string, update: boolean) =>
    request<EnvironmentView>(`/api/projects/${seg(p)}/environment/sync`, json({ update })),
  deleteEnvironmentLog: (p: string, name: string) =>
    request<EnvironmentView>(`/api/projects/${seg(p)}/environment/logs/${seg(name)}`, { method: 'DELETE' }),

  getHistory: (p: string) =>
    request<HistoryPage>(`/api/projects/${seg(p)}/history`),
  undo: (p: string, body: { expect?: string; force?: boolean }) =>
    request<RevertResponse>(`/api/projects/${seg(p)}/history/undo`, json(body)),
  redo: (p: string, body: { expect?: string; force?: boolean }) =>
    request<RevertResponse>(`/api/projects/${seg(p)}/history/redo`, json(body)),
  undoTurn: (p: string, turnId: string, force = false) =>
    request<RevertResponse>(`/api/projects/${seg(p)}/history/undo-turn`, json({ turn_id: turnId, force })),
  turnRange: (p: string, turnId: string) =>
    request<TurnRangeView>(`/api/projects/${seg(p)}/history/turns/${seg(turnId)}`),

  connect: (p: string, source: string, target: string, type: EdgeType) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/edges`, json({ source, target, type })),
  disconnect: (p: string, edge: string) =>
    request<MutationResponse>(`/api/projects/${seg(p)}/edges/${seg(edge)}`, { method: 'DELETE' }),

  // The user's own settings (Phase 9, R1): kept in
  // `config/users/<author id>/` on the server, never in a project and never
  // in history. The author id is `local`: Wocai has one user.
  getMySettings: () => request<UserSettings>('/api/me/settings'),
  // `keepalive`: a change of the settings (a small body) is still sent when
  // the page reloads or closes before the answer comes.
  patchMySettings: (patch: UserSettingsPatch) =>
    request<UserSettings>('/api/me/settings', { method: 'PATCH', body: JSON.stringify(patch), keepalive: true }),
  pinProject: (project: string) => request<UserSettings>(`/api/me/pins/${seg(project)}`, { method: 'PUT' }),
  unpinProject: (project: string) => request<UserSettings>(`/api/me/pins/${seg(project)}`, { method: 'DELETE' }),
  getLayout: (project: string) => request<LayoutView>(`/api/me/layouts/${seg(project)}`),
  putLayout: (project: string, layout: ProjectLayout) =>
    request<void>(`/api/me/layouts/${seg(project)}`, { method: 'PUT', body: JSON.stringify(layout) }),
  deleteLayout: (project: string) => request<void>(`/api/me/layouts/${seg(project)}`, { method: 'DELETE' }),
  // The user's app-wide Assistant memory: one Markdown file in the user's
  // config folder, not undoable. A project's own memory is an ordinary
  // project file (`assistant/memory.md`), read and written with readFile/writeFile.
  getMyMemory: () => request<MemoryText>('/api/me/memory'),
  putMyMemory: (text: string) =>
    request<MemoryText>('/api/me/memory', { method: 'PUT', body: JSON.stringify({ text }) }),
}

import { useEffect, useRef, useState } from 'react'

import { ApiError, api } from '../api/client'
import { LoadFailed } from '../shell/LoadFailed'
import { FAILED, LOADING, ready, type LoadState } from '../shell/loadState'
import { fileChangeSeq, useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'

/** The project-scoped memory file (TASK-048). Named here and nowhere else in
 *  the frontend; the backend's `ASSISTANT_MEMORY` is the same string. */
const PROJECT_MEMORY_PATH = 'assistant/memory.md'
const NOTHING_YET = '(nothing yet)'

/**
 * One textarea and one Save button over a text the caller loads and saves.
 * `initial` is the server's copy; the draft follows it while the user has
 * not typed, so a change from elsewhere (an Assistant `remember`, an edit in
 * VS Code) shows up without clobbering a draft in progress.
 */
function MemoryEditor({ initial, placeholder, onSave }: {
  initial: string | null
  placeholder: string
  onSave: (text: string) => Promise<void>
}) {
  const pushToast = useToastStore((s) => s.push)
  const [draft, setDraft] = useState<string>(initial ?? '')
  const [saving, setSaving] = useState(false)
  const baseRef = useRef<string | null>(initial)
  const savedRef = useRef<string | null>(null)

  // A new server copy is adopted when the draft is clean: untouched, equal
  // to the new copy, or the text this editor just sent — the server may
  // normalize what it was sent (the app-wide file gains a trailing newline),
  // and that must not read as an unsaved edit. A dirty draft keeps its
  // keystrokes and Save writes them over the newer copy. Same rule as
  // FileEditor.
  useEffect(() => {
    const base = baseRef.current
    baseRef.current = initial
    if (initial === base) return
    const saved = savedRef.current
    savedRef.current = null
    setDraft((current) =>
      base === null || current === base || current === initial || current === saved ? (initial ?? '') : current,
    )
  }, [initial])

  const dirty = initial !== null && draft !== initial

  const save = async () => {
    setSaving(true)
    try {
      savedRef.current = draft
      await onSave(draft)
    } catch (failure) {
      savedRef.current = null
      // The server's sentence verbatim: a text holding a configured key is
      // refused with `invalid_name`, and the reason is what the user needs.
      pushToast({ kind: 'error', message: (failure as Error).message })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="memory-editor">
      <textarea
        className="memory-text"
        value={draft}
        placeholder={initial === null ? 'Loading…' : placeholder}
        disabled={initial === null}
        onChange={(event) => setDraft(event.target.value)}
        spellCheck={false}
      />
      <div className="memory-actions">
        <button type="button" onClick={() => void save()} disabled={!dirty || saving}>
          Save
        </button>
        {dirty && <span className="dirty" title="Unsaved changes">●</span>}
      </div>
    </div>
  )
}

/**
 * The app-wide half: `config/assistant-memory.md`. Lives in the app's
 * config folder, never in a project, and no history entry records it — so
 * it is not undoable. Reused by the Settings screen.
 */
export function AppMemoryEditor() {
  const pushToast = useToastStore((s) => s.push)
  const [state, setState] = useState<LoadState<string>>(LOADING)
  const [retryTick, setRetryTick] = useState(0)

  useEffect(() => {
    let cancelled = false
    setState(LOADING)
    api
      .getMemory()
      .then((res) => {
        if (!cancelled) setState(ready(res.text))
      })
      .catch((failure: ApiError) => {
        if (cancelled) return
        pushToast({ kind: 'error', message: failure.message })
        setState(FAILED)
      })
    return () => {
      cancelled = true
    }
  }, [pushToast, retryTick])

  const save = (draft: string) => api.saveMemory(draft).then((res) => setState(ready(res.text)))

  if (state.status === 'failed') {
    return <LoadFailed what="the app-wide memory" onRetry={() => setRetryTick((tick) => tick + 1)} />
  }

  return (
    <div className="memory-scope">
      <p className="memory-hint">
        App-wide — not undoable. Lives in the app's config folder, never in a project.
      </p>
      <MemoryEditor initial={state.status === 'ready' ? state.value : null} placeholder={NOTHING_YET} onSave={save} />
    </div>
  )
}

/**
 * The project half: `assistant/memory.md`, an ordinary project file. Read
 * through the file route (a 404 is "no memory yet"), written through the one
 * write path, so an edit here is a history entry like any other; re-read on
 * a `file.changed` for that path, the way the inspector's FilePane does.
 * Both tabs are refused a text that holds a configured API key: the file
 * route checks this path, the config route checks the app-wide file, and
 * the Assistant refuses to start a turn while either file holds one.
 */
function ProjectMemoryEditor({ projectId }: { projectId: string }) {
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  // A `file.changed` for THIS path re-fetches; any other path is ignored.
  const changeSeq = useCanvasStore(fileChangeSeq(PROJECT_MEMORY_PATH))
  const pushToast = useToastStore((s) => s.push)
  const [state, setState] = useState<LoadState<string>>(LOADING)
  const [retryTick, setRetryTick] = useState(0)

  useEffect(() => {
    let cancelled = false
    setState(LOADING)
    api
      .readFile(projectId, PROJECT_MEMORY_PATH)
      .then((content) => {
        if (!cancelled) setState(ready(content.text ?? ''))
      })
      .catch((failure: ApiError) => {
        if (cancelled) return
        // A 404 here means "no memory yet", a real ready state, not a failure.
        if (failure.code === 'not_found') setState(ready(''))
        else {
          pushToast({ kind: 'error', message: failure.message })
          setState(FAILED)
        }
      })
    return () => {
      cancelled = true
    }
  }, [projectId, changeSeq, pushToast, retryTick])

  const save = (draft: string) =>
    api.writeFile(projectId, PROJECT_MEMORY_PATH, draft).then((res) => {
      replaceFromServer(res.project)
      setState(ready(draft))
    })

  if (state.status === 'failed') {
    return <LoadFailed what="this project's memory" onRetry={() => setRetryTick((tick) => tick + 1)} />
  }

  return (
    <div className="memory-scope">
      <p className="memory-hint">
        This project — <code>{PROJECT_MEMORY_PATH}</code>, undoable like any edit.
      </p>
      <MemoryEditor initial={state.status === 'ready' ? state.value : null} placeholder={NOTHING_YET} onSave={save} />
    </div>
  )
}

type Scope = 'project' | 'app'

/** The collapsible block under the Assistant panel's header: two tabs, one
 *  Markdown file each (SPEC §6, TASK-048). */
export function MemoryDrawer({ projectId }: { projectId: string }) {
  const [scope, setScope] = useState<Scope>('project')
  return (
    <section className="memory-drawer" aria-label="Assistant memory">
      <div className="memory-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={scope === 'project'}
          className={scope === 'project' ? 'active' : ''}
          onClick={() => setScope('project')}
        >
          This project
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={scope === 'app'}
          className={scope === 'app' ? 'active' : ''}
          onClick={() => setScope('app')}
        >
          App-wide
        </button>
      </div>
      {scope === 'project' ? <ProjectMemoryEditor projectId={projectId} /> : <AppMemoryEditor />}
    </section>
  )
}

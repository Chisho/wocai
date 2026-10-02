import { useCallback, useEffect, useRef, useState } from 'react'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { LoadFailed } from '../shell/LoadFailed'
import { useLoad } from '../shell/useLoad'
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
function MemoryEditor({ initial, placeholder, onSave, onDirtyChange }: {
  initial: string | null
  placeholder: string
  onSave: (text: string) => Promise<void>
  /** Tells the owner whether the draft has unsaved changes; false again when
   *  the editor goes away. */
  onDirtyChange?: (dirty: boolean) => void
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

  useEffect(() => {
    onDirtyChange?.(dirty)
    return () => onDirtyChange?.(false)
  }, [dirty, onDirtyChange])

  const save = async () => {
    setSaving(true)
    try {
      savedRef.current = draft
      await onSave(draft)
    } catch (failure) {
      savedRef.current = null
      // The server's sentence verbatim: a text holding a configured key is
      // refused with `invalid_name`, and the reason is what the user needs.
      pushToast({ kind: 'error', message: errorMessage(failure) })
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
 * The app-wide half: the signed-in user's own memory file, in their config
 * folder on the server (R1), never in a project. No history entry records it,
 * so it is not undoable. Reused by Settings → Assistant.
 */
export function AppMemoryEditor({ onDirtyChange }: { onDirtyChange?: (dirty: boolean) => void }) {
  const pushToast = useToastStore((s) => s.push)
  const load = useCallback(() => api.getMyMemory().then((res) => res.text), [])
  const onError = useCallback(
    (failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }),
    [pushToast],
  )
  const { state, retry, set } = useLoad(load, { onError })

  const save = (draft: string) => api.putMyMemory(draft).then((res) => set(res.text))

  if (state.status === 'failed') return <LoadFailed what="your app-wide memory" onRetry={retry} />

  return (
    <div className="memory-scope">
      <p className="memory-hint">All your projects. Not undoable. Kept in your user settings, never in a project.</p>
      <MemoryEditor
        initial={state.status === 'ready' ? state.value : null}
        placeholder={NOTHING_YET}
        onSave={save}
        onDirtyChange={onDirtyChange}
      />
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
  const load = useCallback(
    () =>
      api.readFile(projectId, PROJECT_MEMORY_PATH).then(
        (content) => content.text ?? '',
        (failure: unknown) => {
          // A 404 here means "no memory yet", a real ready state, not a failure.
          if (failure instanceof ApiError && failure.code === 'not_found') return ''
          throw failure
        },
      ),
    [projectId],
  )
  const onError = useCallback(
    (failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }),
    [pushToast],
  )
  const { state, retry, set } = useLoad(load, { reloadOn: changeSeq, onError })

  const save = (draft: string) =>
    api.writeFile(projectId, PROJECT_MEMORY_PATH, draft).then((res) => {
      replaceFromServer(res.project)
      set(draft)
    })

  if (state.status === 'failed') return <LoadFailed what="this project's memory" onRetry={retry} />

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

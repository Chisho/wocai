import { useCallback, useEffect, useRef, useState, type MutableRefObject } from 'react'
import { Rnd } from 'react-rnd'

import { ApiError, api } from '../api/client'
import type { FileContent } from '../api/types'
import { LoadFailed } from '../shell/LoadFailed'
import { FAILED, LOADING, ready, type LoadState } from '../shell/loadState'
import { fileChangeSeq, useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { useWindowStore } from '../store/windowStore'
import { OpenInVsCode } from '../vscode/OpenInVsCode'
import { ConflictBar } from './ConflictBar'
import { FileEditor } from './FileEditor'
import { isImagePath, isRunFile } from './paths'

function errorMessage(failure: unknown): string {
  return failure instanceof Error ? failure.message : 'Something went wrong'
}

/**
 * A raster image (D8): fetched through `readRaw` and shown as an object URL,
 * revoked on unmount or a path change. A 413 (too large) or 415 (not one of
 * the four served types) shows inline (D8a) rather than through the toast.
 */
function ImagePane({ projectId, path }: { projectId: string; path: string }) {
  const [state, setState] = useState<LoadState<string>>(LOADING)
  const [message, setMessage] = useState<string | null>(null)
  const [retryTick, setRetryTick] = useState(0)

  useEffect(() => {
    let cancelled = false
    let url: string | null = null
    setState(LOADING)
    setMessage(null)
    api
      .readRaw(projectId, path)
      .then((blob) => {
        if (cancelled) return
        url = URL.createObjectURL(blob)
        setState(ready(url))
      })
      .catch((failure) => {
        if (cancelled) return
        setMessage(failure instanceof ApiError ? failure.message : errorMessage(failure))
        setState(FAILED)
      })
    return () => {
      cancelled = true
      if (url) URL.revokeObjectURL(url)
    }
  }, [projectId, path, retryTick])

  if (state.status === 'failed') {
    return (
      <div className="inspector-error load-failed" role="alert">
        <span>{message ?? "Couldn't load this image."}</span>
        <button type="button" onClick={() => setRetryTick((tick) => tick + 1)}>
          Retry
        </button>
      </div>
    )
  }
  if (state.status === 'loading') return <div className="inspector-loading">Loading…</div>
  return (
    <div className="file-window-image">
      <img src={state.value} alt={path} />
    </div>
  )
}

/**
 * The window's content: loads `path` once, decides which of the four panes
 * (image, binary, read-only text, editable text) to show, and owns the whole
 * of D8a's stale-save guard — the sha this window loaded, the save that
 * carries it, the 409 it can come back with, and the proactive conflict a
 * live `file.changed` raises while the draft is dirty. `dirtyRef`/`draftRef`
 * are owned by the enclosing `FileWindow`: this writes them on every
 * keystroke so the window's own close button can ask before discarding.
 */
function FileWindowBody({
  projectId,
  path,
  dirtyRef,
  draftRef,
}: {
  projectId: string
  path: string
  dirtyRef: MutableRefObject<boolean>
  draftRef: MutableRefObject<string>
}) {
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const setDirty = useWindowStore((s) => s.setDirty)
  const changeSeq = useCanvasStore(fileChangeSeq(path))
  // The counter as it stood when this window opened: a change older than
  // the window is already in its first read, so only a larger one reloads.
  const openedAtSeq = useRef(changeSeq)
  const pushToast = useToastStore((s) => s.push)
  const [state, setState] = useState<LoadState<FileContent>>(LOADING)
  const [retryTick, setRetryTick] = useState(0)
  const [conflict, setConflict] = useState<{ proactive: boolean } | null>(null)
  // True from the moment `save`/`overwrite` sends the request until its own
  // follow-up `readFile` has rebased `state` on the new sha (fix round 1,
  // Important 1). The backend broadcasts `file.changed` to every subscriber
  // — including the socket that made the write — from inside `store.apply`,
  // before the HTTP response even returns, so this window's own echo of its
  // own save can arrive before `save()`'s `.then()` chain has finished. Without
  // this guard that echo reads as "changed on disk" against a draft that is
  // still (briefly) dirty, and flashes the ConflictBar over a save that
  // actually succeeded.
  const savingRef = useRef(false)
  // Memoized so `FileEditor`'s own reset effect (keyed on `path`/`initial`)
  // can safely depend on it too, without also depending on every render of
  // this component — `dirtyRef`/`draftRef` are stable ref identities.
  const onDraftChange = useCallback(
    (draft: string, dirty: boolean) => {
      draftRef.current = draft
      dirtyRef.current = dirty
      setDirty(path, dirty)
    },
    [draftRef, dirtyRef, setDirty, path],
  )
  // False once this body unmounts (its window closed, or the project left):
  // a save, an overwrite or a reload still in flight then settles without
  // touching state that no longer exists.
  const mountedRef = useRef(true)
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    setState(LOADING)
    setConflict(null)
    api
      .readFile(projectId, path)
      .then((c) => {
        if (!cancelled) setState(ready(c))
      })
      .catch((failure) => {
        if (cancelled) return
        pushToast({ kind: 'error', message: errorMessage(failure) })
        setState(FAILED)
      })
    return () => {
      cancelled = true
    }
  }, [projectId, path, pushToast, retryTick])

  // SPEC §4: a disk edit, a run or the Assistant animates in. Clean draft:
  // adopt silently (the window is not a place the user was mid-edit). Dirty:
  // the ConflictBar shows proactively — before a save is even attempted
  // (D8a) — rather than letting the eventual save fail as a surprise.
  useEffect(() => {
    if (changeSeq <= openedAtSeq.current) return
    // Our own save's echo (fix round 1, Important 1): ignore it entirely —
    // `save`/`overwrite`'s own follow-up `readFile` is what rebases `state`
    // once it actually resolves, so there is nothing for this event to add,
    // and reacting to it (either branch below) can only be wrong.
    if (savingRef.current) return
    if (dirtyRef.current) {
      setConflict({ proactive: true })
      return
    }
    let cancelled = false
    api
      .readFile(projectId, path)
      .then((c) => {
        if (!cancelled) setState(ready(c))
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
    // `dirtyRef`/`savingRef` are listed for the linter only: a ref's identity
    // is always stable, so including it never changes when this effect
    // re-runs.
  }, [changeSeq, projectId, path, dirtyRef, savingRef])

  // Guards against a fast double Ctrl+S (fix round 1, Important 1): a second
  // call while the first is still in flight is a no-op rather than a second
  // concurrent write — `FileEditor`'s own `saving` state disables its Save
  // button, but a keyboard shortcut has no such gate, and the two calls could
  // otherwise race each other's `base_sha`.
  const save = (text: string) => {
    if (savingRef.current) return Promise.resolve()
    savingRef.current = true
    return api
      .writeFile(projectId, path, text, state.status === 'ready' ? state.value.sha : null)
      .then((res) => {
        // Unmounted: the canvas this response describes may no longer be
        // the one on screen (the project was left); the socket's own
        // `canvas.changed` frame covers a window merely closed.
        if (!mountedRef.current) return null
        replaceFromServer(res.project)
        return api.readFile(projectId, path)
      })
      .then((c) => {
        if (!c || !mountedRef.current) return
        setState(ready(c))
        setConflict(null)
      })
      .catch((failure) => {
        if (!mountedRef.current) return
        if (failure instanceof ApiError && failure.code === 'write_conflict') {
          setConflict({ proactive: false })
          return
        }
        pushToast({ kind: 'error', message: errorMessage(failure) })
      })
      .finally(() => {
        savingRef.current = false
      })
  }

  const reload = () => {
    setConflict(null)
    api
      .readFile(projectId, path)
      .then((c) => {
        if (mountedRef.current) setState(ready(c))
      })
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  // "Overwrite": the second save D8a describes, sent unconditionally (no
  // `base_sha`) with whatever the editor currently holds — never the stale
  // text this window loaded. Shares `savingRef` with `save` above: the two
  // are never meaningfully concurrent (Overwrite only ever follows a 409 or a
  // proactive conflict, both of which mean no save is in flight), but a
  // stray double-click is still a no-op rather than two writes.
  const overwrite = () => {
    if (savingRef.current) return Promise.resolve()
    savingRef.current = true
    return api
      .writeFile(projectId, path, draftRef.current)
      .then((res) => {
        // Unmounted: the canvas this response describes may no longer be
        // the one on screen (the project was left); the socket's own
        // `canvas.changed` frame covers a window merely closed.
        if (!mountedRef.current) return null
        replaceFromServer(res.project)
        return api.readFile(projectId, path)
      })
      .then((c) => {
        if (!c || !mountedRef.current) return
        setState(ready(c))
        setConflict(null)
      })
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
      .finally(() => {
        savingRef.current = false
      })
  }

  const fetchDiff = () => api.readFile(projectId, path).then((c) => ({ disk: c.text ?? '', draft: draftRef.current }))

  if (isImagePath(path)) return <ImagePane projectId={projectId} path={path} />

  if (state.status === 'failed') {
    return <LoadFailed what="this file" onRetry={() => setRetryTick((tick) => tick + 1)} />
  }
  if (state.status === 'loading') return <div className="inspector-loading">Loading…</div>

  const content = state.value
  // The backend decides binary-ness by attempting a UTF-8 decode, not by the
  // extension — a `.md` file full of junk bytes still comes back `binary: true`.
  if (content.binary || content.text === null) {
    return (
      <div className="inspector-binary">
        <span className="inspector-binary-name">{path.split('/').pop()}</span>
        <span className="inspector-binary-hint">binary file — open in VS Code</span>
      </div>
    )
  }

  return (
    <>
      {conflict && (
        <ConflictBar
          proactive={conflict.proactive}
          onReload={reload}
          onOverwrite={overwrite}
          onFetchDiff={fetchDiff}
        />
      )}
      <FileEditor
        path={path}
        initial={content.text}
        onSave={save}
        readOnly={isRunFile(path)}
        onDraftChange={onDraftChange}
      />
    </>
  )
}

/**
 * One floating file window (D8): a `react-rnd` box — drag by its title bar,
 * resize, bounded to the browser window, brought to the front on any click
 * inside it. Rendered once per open path by `WindowLayer`, and kept mounted
 * (just `hidden`) while minimized so an unsaved draft survives the round trip
 * to the canvas panel's minimized-file tray and back (`MinimizedFilesTray.tsx`).
 */
export function FileWindow({ projectId, path }: { projectId: string; path: string }) {
  const win = useWindowStore((s) => s.windows[path])
  const focus = useWindowStore((s) => s.focus)
  const move = useWindowStore((s) => s.move)
  const resize = useWindowStore((s) => s.resize)
  const minimize = useWindowStore((s) => s.minimize)
  const close = useWindowStore((s) => s.close)
  const dirtyRef = useRef(false)
  const draftRef = useRef('')
  const [confirmClose, setConfirmClose] = useState(false)

  if (!win) return null

  const requestClose = () => {
    if (dirtyRef.current) {
      setConfirmClose(true)
      return
    }
    close(path)
  }

  return (
    <div
      className="file-window-wrapper"
      data-testid={`file-window-${path}`}
      hidden={win.minimized}
      style={{ zIndex: win.z }}
      onMouseDownCapture={() => focus(path)}
    >
      <Rnd
        className="file-window"
        // react-rnd's own default style hard-codes `display: 'inline-block'`
        // on this element (`resizableStyle` in `react-rnd/lib/index.js`) and
        // merges it *after* `.file-window`'s own `display: flex` — an inline
        // style always wins over a class regardless of source order, so
        // without this override the title bar and body were never flex
        // siblings at all: `.file-window-body` sized to its full content
        // height (every line of a long file) instead of the window's own
        // bounded height, and `.file-window`'s `overflow: hidden` clipped
        // whatever didn't fit with no scrollbar to reach it. This is the
        // root cause of the "large files can't scroll" bug.
        style={{ display: 'flex', flexDirection: 'column' }}
        position={win.position}
        size={win.size}
        bounds="window"
        minWidth={320}
        minHeight={200}
        dragHandleClassName="file-window-titlebar"
        onDragStop={(_event, data) => move(path, { x: data.x, y: data.y })}
        onResizeStop={(_event, _direction, ref, _delta, position) =>
          resize(path, { width: ref.offsetWidth, height: ref.offsetHeight }, position)
        }
      >
        <div className="file-window-titlebar">
          <span className="file-window-path" title={path}>
            {path}
          </span>
          <OpenInVsCode projectId={projectId} relpath={path} label="VS Code" />
          <button type="button" aria-label="Minimize" onClick={() => minimize(path)}>
            —
          </button>
          <button type="button" aria-label="Close" onClick={requestClose}>
            ×
          </button>
        </div>
        {confirmClose && (
          <div className="file-window-confirm-close" role="alert">
            <span>Discard unsaved changes?</span>
            <button
              type="button"
              onClick={() => {
                setConfirmClose(false)
                close(path)
              }}
            >
              Discard &amp; close
            </button>
            <button type="button" onClick={() => setConfirmClose(false)}>
              Cancel
            </button>
          </div>
        )}
        <div className="file-window-body">
          <FileWindowBody projectId={projectId} path={path} dirtyRef={dirtyRef} draftRef={draftRef} />
        </div>
      </Rnd>
    </div>
  )
}

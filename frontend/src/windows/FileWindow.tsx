import { Code, CopyPlus } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type MutableRefObject } from 'react'
import { Rnd } from 'react-rnd'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { isRecord } from '../files/fileScopes'
import { MarkdownView } from '../markdown/MarkdownView'
import { LoadFailed } from '../shell/LoadFailed'
import { MARKDOWN_TOGGLE_KEY, matchesKey } from '../shell/shortcuts'
import { useLoad } from '../shell/useLoad'
import { selectScriptRuns, useAppStore } from '../store/appStore'
import { fileChangeSeq, useCanvasStore } from '../store/canvasStore'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'
import { topWindowPath, useWindowStore, type MarkdownMode } from '../store/windowStore'
import { OpenInVsCode } from '../vscode/OpenInVsCode'
import { ConflictBar } from './ConflictBar'
import { localStamp } from './copyStamp'
import { FileEditor } from './FileEditor'
import { focusWindow, forgetWindowFocus, windowPaneReady } from './focusWindow'
import { isImagePath, isMarkdownPath, scriptAgent, splitPath } from './paths'
import { shellArea } from './placement'

/**
 * A raster image (D8): fetched through `readRaw` and shown as an object URL,
 * made and revoked by the effect that puts it on the `<img>` — so a URL
 * exists only while that image shows it. A 413 (too large) or 415 (not one
 * of the four served types) shows inline (D8a) rather than through the toast.
 */
function ImagePane({ projectId, path }: { projectId: string; path: string }) {
  const [message, setMessage] = useState<string | null>(null)
  const load = useCallback(() => api.readRaw(projectId, path), [projectId, path])
  const { state, retry } = useLoad(load, { onError: (failure) => setMessage(errorMessage(failure)) })
  const imageRef = useRef<HTMLImageElement>(null)

  // A layout effect: the URL is on the `<img>` before the first paint, so
  // the alt text never flashes in its place.
  useLayoutEffect(() => {
    const image = imageRef.current
    if (state.status !== 'ready' || !image) return
    const url = URL.createObjectURL(state.value)
    image.src = url
    return () => URL.revokeObjectURL(url)
  }, [state])

  if (state.status === 'failed') {
    return (
      <div className="inspector-error load-failed" role="alert">
        <span>{message ?? "Couldn't load this image."}</span>
        <button type="button" onClick={retry}>
          Retry
        </button>
      </div>
    )
  }
  if (state.status === 'loading') return <div className="inspector-loading">Loading…</div>
  return (
    <div className="file-window-image">
      <img ref={imageRef} alt={path} />
    </div>
  )
}

/**
 * A text window's content: loads `path` once, decides which of the three
 * panes (binary, read-only text, editable text) to show — an image never
 * comes here (`FileWindow` renders `ImagePane` for it instead) — and owns
 * the whole of D8a's stale-save guard: the sha this window loaded, the save that
 * carries it, the 409 it can come back with, and the proactive conflict a
 * live `file.changed` raises while the draft is dirty. `dirtyRef`/`draftRef`
 * are owned by the enclosing `FileWindow`: this writes them on every
 * keystroke so the window's own close button can ask before discarding.
 * `onTextReady` tells the window whether a text body has loaded (the
 * Markdown toggle shows only then).
 */
function FileWindowBody({
  projectId,
  path,
  dirtyRef,
  draftRef,
  view,
  renderedDraft,
  onTextReady,
}: {
  projectId: string
  path: string
  dirtyRef: MutableRefObject<boolean>
  draftRef: MutableRefObject<string>
  /** For a Markdown file, the view that shows; null for any other file. */
  view: MarkdownMode | null
  /** The unsaved text that the rendered view shows: the window takes it from
   *  `draftRef` at the toggle. Used only while the draft is unsaved. */
  renderedDraft: string
  onTextReady: (ready: boolean) => void
}) {
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const setDirty = useWindowStore((s) => s.setDirty)
  const changeSeq = useCanvasStore(fileChangeSeq(path))
  // The counter as it stood when this window opened: a change older than
  // the window is already in its first read, so only a larger one reloads.
  const openedAtSeq = useRef(changeSeq)
  const pushToast = useToastStore((s) => s.push)
  const load = useCallback(() => api.readFile(projectId, path), [projectId, path])
  const onLoadError = useCallback(
    (failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }),
    [pushToast],
  )
  const { state, retry, set: setContent } = useLoad(load, { onError: onLoadError })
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
  // A Markdown file also keeps whether its draft is unsaved as state: the
  // rendered view shows the draft, saved or not ("edits happen in raw"). The
  // text stays in `draftRef`, so a key re-renders nothing: the state changes
  // only when the flag does.
  const [unsaved, setUnsaved] = useState(false)
  const markdownFile = isMarkdownPath(path)
  // Memoized so `FileEditor`'s own reset effect (keyed on `path`/`initial`)
  // can safely depend on it too, without also depending on every render of
  // this component — `dirtyRef`/`draftRef` are stable ref identities.
  const onDraftChange = useCallback(
    (draft: string, dirty: boolean) => {
      draftRef.current = draft
      dirtyRef.current = dirty
      setDirty(path, dirty)
      if (markdownFile) setUnsaved(dirty)
    },
    [draftRef, dirtyRef, setDirty, path, markdownFile],
  )
  const textReady = state.status === 'ready' && !state.value.binary && state.value.text !== null
  useEffect(() => {
    onTextReady(textReady)
  }, [textReady, onTextReady])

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
        if (!cancelled) setContent(c)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
    // `dirtyRef`/`savingRef` are listed for the linter only: a ref's identity
    // is always stable, so including it never changes when this effect
    // re-runs.
  }, [changeSeq, projectId, path, dirtyRef, savingRef, setContent])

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
        setContent(c)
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
        if (mountedRef.current) setContent(c)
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
        setContent(c)
        setConflict(null)
      })
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
      .finally(() => {
        savingRef.current = false
      })
  }

  const fetchDiff = () => api.readFile(projectId, path).then((c) => ({ disk: c.text ?? '', draft: draftRef.current }))

  if (state.status === 'failed') {
    return <LoadFailed what="this file" onRetry={retry} />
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

  const readOnly = isRecord(path)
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
      {view === 'rendered' && <MarkdownView projectId={projectId} path={path} text={unsaved ? renderedDraft : content.text} readOnly={readOnly} />}
      {/* The raw editor stays mounted while the rendered view shows, so its
          draft survives a round trip through the toggle. */}
      <div className="file-window-editor" hidden={view === 'rendered'}>
        <FileEditor path={path} initial={content.text} onSave={save} readOnly={readOnly} onDraftChange={onDraftChange} />
      </div>
    </>
  )
}

/**
 * Where focus goes once a window closes from the inside (Escape, its close
 * button, "Discard & close"): into the window now on top, or, with none
 * left, the canvas pane. Never `<body>`, where the next key press would
 * reach nothing.
 */
function focusAfterClose(): void {
  const next = topWindowPath(useWindowStore.getState())
  if (next) focusWindow(next)
  else document.querySelector<HTMLElement>('[data-testid="canvas"]')?.focus()
}

/**
 * One floating file window (D8): a `react-rnd` box — drag by its title bar,
 * resize, bounded to the browser window, brought to the front on any click
 * inside it. Maximize (the button, or a double-click on the title bar) fills
 * the shell under the toolbar. Escape restores a maximized window; else it
 * asks to close, as the close button does, so a dirty window only ever shows
 * its question (R19). A Markdown file opens rendered; the title bar's toggle
 * and MARKDOWN_TOGGLE_KEY switch to the raw editor and back, and the window
 * store keeps the last view of each file (R22). Rendered once for each open
 * path by `WindowLayer`, and kept mounted (only `hidden`) while minimized, so
 * an unsaved draft survives the round trip to the canvas panel's
 * minimized-file tray and back (`MinimizedFilesTray.tsx`).
 */
export function FileWindow({ projectId, path }: { projectId: string; path: string }) {
  const win = useWindowStore((s) => s.windows[path])
  const focus = useWindowStore((s) => s.focus)
  const move = useWindowStore((s) => s.move)
  const resize = useWindowStore((s) => s.resize)
  const minimize = useWindowStore((s) => s.minimize)
  const toggleMaximize = useWindowStore((s) => s.toggleMaximize)
  const close = useWindowStore((s) => s.close)
  const markdown = isMarkdownPath(path) && !isImagePath(path)
  const view = useWindowStore((s) => (markdown ? (s.markdownView[path] ?? 'rendered') : null))
  const openRunScript = useShellStore((s) => s.openRunScript)
  const scriptRuns = useAppStore(selectScriptRuns)
  const focused = useWindowStore((s) => topWindowPath(s) === path)
  const dirtyRef = useRef(false)
  const draftRef = useRef('')
  const [confirmClose, setConfirmClose] = useState(false)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  // True from the click on Save a copy until its answer: one request at a time.
  // The ref stops a second click before the render that disables the button.
  const [copying, setCopying] = useState(false)
  const copyingRef = useRef(false)
  // False once this window closed: the response then describes a canvas that
  // may not be on screen (the project was left); the socket's own
  // `canvas.changed` frame covers a window merely closed.
  const mountedRef = useRef(true)
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])
  // The Markdown toggle is for a text body: it is hidden, and its key does
  // nothing, until one has loaded (not while loading, not for a binary file).
  const [textLoaded, setTextLoaded] = useState(false)
  const canToggle = markdown && textLoaded
  // A window that a link opened takes the focus into its pane once the text is there.
  useEffect(() => {
    if (textLoaded) windowPaneReady(path)
  }, [textLoaded, path])
  useEffect(() => () => forgetWindowFocus(path), [path])
  // The unsaved text of the raw editor, taken at the toggle to the rendered
  // view. The editor keeps the draft in `draftRef`; a key sets no state.
  const [renderedDraft, setRenderedDraft] = useState('')
  // The discard question takes focus when it opens, so Tab and Enter act on
  // it rather than on the editor behind it; Cancel puts focus back here.
  const cancelRef = useRef<HTMLButtonElement>(null)
  const focusBeforeConfirm = useRef<HTMLElement | null>(null)
  useEffect(() => {
    if (confirmClose) cancelRef.current?.focus()
  }, [confirmClose])

  // Focus follows the pane that shows. The toggle hides the focused editor,
  // and focus would drop to the page, where Escape and the toggle key reach
  // no window. Rendered view: `MarkdownView` takes focus when it mounts, which
  // covers a window that opens rendered; this takes the editor back.
  const wrapperRef = useRef<HTMLDivElement>(null)
  const previousView = useRef(view)
  useEffect(() => {
    const before = previousView.current
    previousView.current = view
    if (view === 'raw' && before === 'rendered') {
      wrapperRef.current
        ?.querySelector<HTMLElement>('.file-window-editor .cm-content, .file-window-editor textarea')
        ?.focus()
    }
  }, [view])

  // The one place that flips this window's view: the title bar's button and
  // the toggle key both call it. It reads the store, so it never goes stale.
  const toggleView = useCallback(() => {
    const state = useWindowStore.getState()
    const toRendered = (state.markdownView[path] ?? 'rendered') === 'raw'
    if (toRendered) setRenderedDraft(draftRef.current)
    state.setMarkdownView(path, toRendered ? 'rendered' : 'raw')
  }, [path])

  // The toggle key is caught at the document, not at this window's own
  // element: with the keyboard focus outside it, the browser would take the
  // key (Chrome opens its address bar on Ctrl+E). Every Markdown window
  // listens; only the one on top acts, and none acts while a modal dialog is
  // open (Settings, the script run, the file import, the undo conflict).
  useEffect(() => {
    if (!canToggle) return
    const onKey = (event: KeyboardEvent) => {
      // An editor that used the key itself has already called preventDefault.
      if (event.defaultPrevented || !matchesKey(event, MARKDOWN_TOGGLE_KEY)) return
      if (topWindowPath(useWindowStore.getState()) !== path) return
      for (const modal of document.querySelectorAll('[aria-modal="true"]')) {
        if (!wrapperRef.current?.contains(modal)) return
      }
      event.preventDefault()
      toggleView()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [canToggle, path, toggleView])

  if (!win) return null

  const closeWindow = () => {
    close(path)
    focusAfterClose()
  }

  const requestClose = () => {
    if (dirtyRef.current) {
      focusBeforeConfirm.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
      setConfirmClose(true)
      return
    }
    closeWindow()
  }

  const cancelClose = () => {
    setConfirmClose(false)
    focusBeforeConfirm.current?.focus()
    focusBeforeConfirm.current = null
  }

  // A copy takes the file as it is on disk, and the stamp is the local time
  // of this browser (the server never makes one).
  const saveCopy = () => {
    if (copyingRef.current) return
    copyingRef.current = true
    setCopying(true)
    api
      .saveCopy(projectId, path, localStamp(new Date()))
      .then((res) => {
        if (mountedRef.current) replaceFromServer(res.project)
        pushToast({ kind: 'info', message: `Saved a copy as ${res.path}.` })
      })
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
      .finally(() => {
        copyingRef.current = false
        if (mountedRef.current) setCopying(false)
      })
  }

  const toggleTip = `${view === 'raw' ? 'Show rendered' : 'Show raw Markdown'} (${MARKDOWN_TOGGLE_KEY.label})`

  const maximized = win.restoreTo !== null
  const { folder, name } = splitPath(path)
  // In sandbox mode no script run exists (SPEC §4): no Run button.
  const scriptAgentOf = scriptRuns ? scriptAgent(path) : null

  return (
    <div
      ref={wrapperRef}
      className={`file-window-wrapper${focused ? ' file-window-focused' : ''}${maximized ? ' file-window-maximized' : ''}`}
      data-testid={`file-window-${path}`}
      // Focusable by script only: a window that opened from a link takes the
      // focus before its pane has loaded (`focusWindow`).
      tabIndex={-1}
      hidden={win.minimized}
      style={{ zIndex: win.z }}
      onMouseDownCapture={() => focus(path)}
      onFocusCapture={() => {
        if (!focused) focus(path)
      }}
      onKeyDown={(event) => {
        // An editor that used the key itself (closing its search panel or a
        // completion list) has already called preventDefault.
        if (event.defaultPrevented) return
        if (event.key !== 'Escape') return
        event.preventDefault()
        if (confirmClose) cancelClose()
        else if (maximized) toggleMaximize(path, shellArea())
        else requestClose()
      }}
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
        disableDragging={maximized}
        enableResizing={!maximized}
        dragHandleClassName="file-window-titlebar"
        onDragStop={(_event, data) => move(path, { x: data.x, y: data.y })}
        onResizeStop={(_event, _direction, ref, _delta, position) =>
          resize(path, { width: ref.offsetWidth, height: ref.offsetHeight }, position)
        }
      >
        <div
          className="file-window-titlebar"
          onDoubleClick={(event) => {
            if ((event.target as HTMLElement).closest('button, a, input')) return
            toggleMaximize(path, shellArea())
          }}
        >
          <span className="file-window-title" title={path}>
            <span className="file-window-name">{name}</span>
            {folder && <span className="file-window-folder">{folder}</span>}
          </span>
          {scriptAgentOf && (
            <button
              type="button"
              // A run starts the file on disk: unsaved text would not run.
              disabled={win.dirty}
              title={win.dirty ? 'Save the file first' : `Run this script as a script run of agent ${scriptAgentOf}`}
              onClick={() => openRunScript({ agent: scriptAgentOf, path })}
            >
              Run
            </button>
          )}
          <button
            type="button"
            className="wc-icon-btn"
            aria-label="Save a copy"
            // A copy is made from the file on disk: unsaved text would not be in it.
            disabled={win.dirty || copying}
            title={
              win.dirty
                ? 'Save your changes first. A copy takes the file as it is on disk.'
                : 'Save a copy of this file in files/, with the date and time in its name'
            }
            onClick={saveCopy}
          >
            <CopyPlus aria-hidden="true" strokeWidth={1.5} />
          </button>
          <OpenInVsCode projectId={projectId} relpath={path} label="VS Code" />
          {canToggle && (
            <button
              type="button"
              className="wc-icon-btn wc-md-toggle"
              aria-label="Show raw Markdown"
              aria-pressed={view === 'raw'}
              title={toggleTip}
              onClick={toggleView}
            >
              <Code aria-hidden="true" strokeWidth={1.5} />
            </button>
          )}
          <button type="button" aria-label="Minimize" title="Minimize" onClick={() => minimize(path)}>
            —
          </button>
          <button
            type="button"
            aria-label={maximized ? 'Restore size' : 'Maximize'}
            title={maximized ? 'Restore size (Esc)' : 'Maximize'}
            onClick={() => toggleMaximize(path, shellArea())}
          >
            {maximized ? '❐' : '□'}
          </button>
          <button type="button" aria-label="Close" title="Close" onClick={requestClose}>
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
                closeWindow()
              }}
            >
              Discard &amp; close
            </button>
            <button type="button" ref={cancelRef} onClick={cancelClose}>
              Cancel
            </button>
          </div>
        )}
        <div className="file-window-body">
          {/* An image never goes through the text read (or its error toast). */}
          {isImagePath(path) ? (
            <ImagePane projectId={projectId} path={path} />
          ) : (
            <FileWindowBody
              projectId={projectId}
              path={path}
              dirtyRef={dirtyRef}
              draftRef={draftRef}
              view={view}
              renderedDraft={renderedDraft}
              onTextReady={setTextLoaded}
            />
          )}
        </div>
      </Rnd>
    </div>
  )
}

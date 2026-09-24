import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type KeyboardEvent,
} from 'react'

import { ApiError, api } from '../api/client'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { AttachmentChip } from './AttachmentChip'
import { ATTACHMENTS_CAP, attachmentCapMessage, newlyImportedPaths, uploadCapMessage, visibleAttachEntries } from './format'

/** How tall the textarea is allowed to grow before it scrolls internally
 *  instead of pushing the rest of the panel around. */
const MAX_TEXTAREA_PX = 200

const UNPLACED_DRAG_TYPE = 'application/wocai-unplaced'

function errorMessage(failure: unknown): string {
  if (failure instanceof ApiError && failure.detail) return `${failure.message} — ${failure.detail}`
  return failure instanceof Error ? failure.message : 'Something went wrong'
}

/**
 * One folder's own listing, keyed by `dir` at the call site so switching
 * folders remounts this rather than reusing it (TASK-057 lint: a fresh
 * mount starts `entries` at its own initial `null` — a "loading" state that
 * needs no explicit reset inside the effect, unlike `setEntries(null)`
 * would). Every `setEntries` here runs inside the fetch's own callback, not
 * synchronously in the effect body.
 */
function AttachPickerListing({ projectId, dir, onNavigate, onPick, onClose }: {
  projectId: string
  dir: string
  onNavigate: (dir: string) => void
  onPick: (path: string) => void
  onClose: () => void
}) {
  const pushToast = useToastStore((s) => s.push)
  const [entries, setEntries] = useState<string[] | null>(null)

  useEffect(() => {
    let cancelled = false
    api
      .listDir(projectId, dir)
      .then((res) => {
        if (!cancelled) setEntries(visibleAttachEntries(dir, res.entries))
      })
      .catch((failure) => {
        if (cancelled) return
        pushToast({ kind: 'error', message: errorMessage(failure) })
        onClose()
      })
    return () => {
      cancelled = true
    }
  }, [projectId, dir, pushToast, onClose])

  return (
    <ul className="attach-picker-list">
      {entries === null && <li className="settings-empty">Loading…</li>}
      {entries?.length === 0 && <li className="settings-empty">Empty.</li>}
      {entries?.map((entry) => {
        const folder = entry.endsWith('/')
        const trimmed = folder ? entry.slice(0, -1) : entry
        const name = trimmed.split('/').pop() ?? trimmed
        return (
          <li key={entry}>
            {folder ? (
              <button type="button" className="link" onClick={() => onNavigate(trimmed)}>
                {name}/
              </button>
            ) : (
              <button type="button" className="link" onClick={() => onPick(entry)}>
                {name}
              </button>
            )}
          </li>
        )
      })}
    </ul>
  )
}

/**
 * A small popover onto the project's own files (D11: "picked from a small
 * project-file picker"), folder by folder — the same shape `RunLinks`' file
 * listing already uses (`api.listDir`, a trailing slash marks a folder).
 * Picking a file attaches its path and closes the popover.
 */
function AttachPicker({ projectId, onPick, onClose }: {
  projectId: string
  onPick: (path: string) => void
  onClose: () => void
}) {
  const [dir, setDir] = useState('')
  const up = () => setDir(dir.split('/').filter(Boolean).slice(0, -1).join('/'))

  return (
    <div className="attach-picker" role="dialog" aria-label="Attach a project file">
      <div className="attach-picker-path">
        <button type="button" className="link" onClick={up} disabled={!dir}>
          .. up
        </button>
        <span className="attach-picker-current">/{dir}</span>
        <button type="button" className="link" onClick={onClose}>
          Close
        </button>
      </div>
      <AttachPickerListing key={dir} projectId={projectId} dir={dir} onNavigate={setDir} onPick={onPick} onClose={onClose} />
    </div>
  )
}

export function Composer({ projectId, disabled, busy, onSend, onCancel }: {
  projectId: string
  disabled: boolean
  busy: boolean
  onSend: (text: string, attachments: string[]) => Promise<void>
  onCancel: () => void
}) {
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const [text, setText] = useState('')
  const [attachments, setAttachments] = useState<string[]>([])
  const [sending, setSending] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [pickerOpen, setPickerOpen] = useState(false)
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const inputDisabled = disabled || busy

  // Auto-grow (TASK-057): reset to one row's height first so a deleted line
  // shrinks the box back down, then grow to fit the content, capped so a long
  // paste scrolls inside the box instead of pushing the turn list off screen.
  useLayoutEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_PX)}px`
  }, [text])

  const addAttachments = (paths: string[]) => {
    setAttachments((current) => {
      const message = attachmentCapMessage(current.length, paths.length)
      if (message) pushToast({ kind: 'info', message })
      const room = Math.max(0, ATTACHMENTS_CAP - current.length)
      const fresh = paths.filter((path) => !current.includes(path)).slice(0, room)
      return fresh.length > 0 ? [...current, ...fresh] : current
    })
  }

  const removeAttachment = (path: string) => setAttachments((current) => current.filter((p) => p !== path))

  const uploadOsFiles = async (files: File[]) => {
    // The cap is checked before anything is imported (fix round 1, Important
    // 2): importing writes to disk, creates a canvas Input node and a history
    // entry per file, so refusing after the fact — the way `addAttachments`
    // does for a path that costs nothing to attach — would still have done
    // all of that for a file the turn was never going to carry. The whole
    // drop is refused, not sliced to what fits, so the files that *would*
    // have fit are not imported as a side effect of the ones that would not.
    const capMessage = uploadCapMessage(attachments.length, files.length)
    if (capMessage) {
      pushToast({ kind: 'info', message: capMessage })
      return
    }
    setUploading(true)
    const beforeIds = new Set(useCanvasStore.getState().nodes.map((n) => n.id))
    try {
      const res = await api.importFiles(projectId, files, { x: 80, y: 80 })
      replaceFromServer(res.project)
      addAttachments(newlyImportedPaths(beforeIds, res.project.canvas.nodes))
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    } finally {
      setUploading(false)
    }
  }

  const send = () => {
    const trimmed = text.trim()
    if (!trimmed || inputDisabled || sending) return
    setSending(true)
    onSend(trimmed, attachments)
      .then(() => {
        setText('')
        setAttachments([])
      })
      .catch(() => {
        // The failure is already toasted by the caller — the draft (text and
        // attachments) is kept exactly as typed, so retrying costs nothing.
      })
      .finally(() => setSending(false))
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // `isComposing` (fix round 1, Important 3): an IME (typing Japanese,
    // Chinese, Korean, …) commits its candidate with an Enter that must land
    // in the text, not send the turn — the composition is still open, so
    // `key === 'Enter'` fires before the user ever meant to submit anything.
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      send()
    }
  }

  const onFilePicked = (event: ChangeEvent<HTMLInputElement>) => {
    const files = event.target.files
    if (files && files.length > 0) void uploadOsFiles(Array.from(files))
    event.target.value = ''
  }

  const onDragOver = (event: DragEvent<HTMLFormElement>) => {
    if (inputDisabled) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'copy'
  }

  const onDrop = (event: DragEvent<HTMLFormElement>) => {
    if (inputDisabled) return
    event.preventDefault()
    if (event.dataTransfer.files.length > 0) {
      void uploadOsFiles(Array.from(event.dataTransfer.files))
      return
    }
    const unplaced = event.dataTransfer.getData(UNPLACED_DRAG_TYPE)
    if (unplaced) addAttachments([unplaced])
  }

  return (
    <form
      className="assistant-composer"
      onDragOver={onDragOver}
      onDrop={onDrop}
      onSubmit={(event) => {
        event.preventDefault()
        send()
      }}
    >
      {attachments.length > 0 && (
        <div className="composer-attachments">
          {attachments.map((path) => (
            <AttachmentChip key={path} path={path} onRemove={() => removeAttachment(path)} />
          ))}
        </div>
      )}
      <textarea
        ref={textareaRef}
        value={text}
        placeholder={disabled ? 'Choose an Assistant model in Settings first' : 'Tell the Assistant what to build…'}
        disabled={inputDisabled}
        rows={1}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <div className="assistant-composer-actions">
        <div className="assistant-composer-attach">
          <input ref={fileInputRef} type="file" multiple hidden onChange={onFilePicked} aria-label="Upload a file" />
          <button
            type="button"
            disabled={inputDisabled || uploading}
            onClick={() => fileInputRef.current?.click()}
            title="Upload a file from your computer"
          >
            Upload…
          </button>
          <button
            type="button"
            className={pickerOpen ? 'active' : ''}
            disabled={inputDisabled}
            aria-pressed={pickerOpen}
            onClick={() => setPickerOpen((open) => !open)}
            title="Attach a file already in this project"
          >
            Attach
          </button>
        </div>
        {busy ? (
          <button type="button" onClick={onCancel}>
            Cancel
          </button>
        ) : (
          <button type="submit" disabled={inputDisabled || sending || !text.trim()}>
            Send
          </button>
        )}
      </div>
      {pickerOpen && (
        <AttachPicker
          projectId={projectId}
          onPick={(path) => {
            addAttachments([path])
            setPickerOpen(false)
          }}
          onClose={() => setPickerOpen(false)}
        />
      )}
    </form>
  )
}

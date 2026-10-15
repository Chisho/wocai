import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FocusEvent,
  type KeyboardEvent,
  type SyntheticEvent,
} from 'react'
import { ArrowUp, Plus, Square } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { FILE_DRAG_TYPE, filesToUploads } from '../files/transfer'
import { INDEX_TRUNCATED_NOTE, readRootIndexes, type RootsIndex } from '../files/useScopeIndex'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { focusFirstItem, onMenuKeyDown, useDismiss } from '../ui/menu'
import { splitPath } from '../windows/paths'
import { AttachmentChip } from './AttachmentChip'
import { ContextMeter } from './ContextMeter'
import { ATTACHMENTS_CAP, attachmentCapMessage, newlyImportedPaths, uploadCapMessage } from './format'
import { matchFiles, mentionAt, withoutMention, type Mention } from './mention'
import { ModelPicker } from './ModelPicker'

export interface ComposerProps {
  projectId: string
  /** False while the user has no Assistant model: the user can type, not send. */
  canSend: boolean
  /** A turn runs: Send becomes Stop, and Esc stops it. */
  busy: boolean
  onSend: (text: string, attachments: string[]) => Promise<void>
  onCancel: () => void
  onOpenMemory: () => void
  onManageModels: () => void
}

/**
 * The message box of the Assistant (SPEC §6, Composer.md): the attachments
 * as capsules, the text field (Enter sends, Shift+Enter adds a line, `@`
 * lists the project files), the + menu, the model picker, the context
 * meter, and Send, which becomes Stop during a turn. During a turn the user
 * can type the next message but not send it.
 */
export function Composer({ projectId, canSend, busy, onSend, onCancel, onOpenMemory, onManageModels }: ComposerProps) {
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const [text, setText] = useState('')
  const [attachments, setAttachments] = useState<string[]>([])
  const [sending, setSending] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [mention, setMention] = useState<Mention | null>(null)
  const [index, setIndex] = useState<RootsIndex | 'failed' | null>(null)
  const [active, setActive] = useState(0)
  const [plusOpen, setPlusOpen] = useState(false)
  const formRef = useRef<HTMLFormElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const plusRef = useRef<HTMLDivElement>(null)
  const plusMenuRef = useRef<HTMLDivElement>(null)
  const plusButtonRef = useRef<HTMLButtonElement>(null)
  const caretRef = useRef<number | null>(null)
  const listRef = useRef<HTMLUListElement>(null)
  const listId = useId()

  // The field grows with its text; the CSS stops it at ten lines, then it
  // scrolls. A caret that the + menu asked for is set after the new text.
  useLayoutEffect(() => {
    const element = textareaRef.current
    if (!element) return
    element.style.height = 'auto'
    element.style.height = `${element.scrollHeight}px`
    if (caretRef.current !== null) {
      element.focus()
      element.setSelectionRange(caretRef.current, caretRef.current)
      caretRef.current = null
    }
  }, [text])

  // The `@` list reads the file index of files/ and agents/ each time it
  // opens (the index holds no store-owned file). A list that closes drops the
  // index, so the next one never shows an old answer.
  const listOpen = mention !== null
  useEffect(() => {
    if (!listOpen) return
    let cancelled = false
    readRootIndexes(projectId, ['files', 'agents']).then(
      (loaded) => {
        if (!cancelled) setIndex(loaded)
      },
      () => {
        if (!cancelled) setIndex('failed')
      },
    )
    return () => {
      cancelled = true
      setIndex(null)
    }
  }, [listOpen, projectId])
  const matches = mention && index && index !== 'failed' ? matchFiles(index.paths, mention.query) : []

  // Esc stops the turn, but only when focus is in the Assistant panel (R19).
  // A menu or the `@` list that used the key first marks it as handled.
  useEffect(() => {
    if (!busy) return
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      const panel = formRef.current?.closest('[data-assistant-panel]')
      if (!panel || !panel.contains(document.activeElement)) return
      onCancel()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [busy, onCancel])

  const closePlus = useCallback(() => setPlusOpen(false), [])
  useDismiss(plusRef, plusOpen, closePlus)
  useEffect(() => {
    if (plusOpen) focusFirstItem(plusMenuRef.current)
  }, [plusOpen])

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

  // The cap is checked before anything is imported: an upload writes the
  // file, makes an Input node and a history entry (SPEC §6: an upload from
  // the chat becomes an Input).
  const uploadOsFiles = async (files: File[]) => {
    const capMessage = uploadCapMessage(attachments.length, files.length)
    if (capMessage) {
      pushToast({ kind: 'info', message: capMessage })
      return
    }
    setUploading(true)
    const beforeIds = new Set(useCanvasStore.getState().nodes.map((node) => node.id))
    try {
      const res = await api.importFiles(projectId, filesToUploads(files), { place: { x: 80, y: 80 } })
      replaceFromServer(res.project)
      addAttachments(newlyImportedPaths(beforeIds, res.project.canvas.nodes))
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    } finally {
      setUploading(false)
    }
  }

  const pick = (path: string) => {
    if (mention) {
      setText((current) => withoutMention(current, mention))
      // The caret stays where the `@word` was.
      caretRef.current = mention.start
    }
    setMention(null)
    addAttachments([path])
    textareaRef.current?.focus()
  }

  // "Attach a project file…": the same list as `@`.
  const startMention = () => {
    const caret = textareaRef.current?.selectionStart ?? text.length
    const before = text.slice(0, caret)
    const glue = before === '' || /\s$/.test(before) ? '@' : ' @'
    const at = before.length + glue.length
    caretRef.current = at
    setText(before + glue + text.slice(caret))
    setMention({ start: at - 1, query: '' })
    setActive(0)
  }

  const send = () => {
    const trimmed = text.trim()
    if (!trimmed || !canSend || busy || sending) return
    setSending(true)
    onSend(trimmed, attachments)
      .then(() => {
        setText('')
        setAttachments([])
        setMention(null)
      })
      .catch(() => {
        // The caller shows the failure; the draft stays as it was.
      })
      .finally(() => setSending(false))
  }

  const onChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    const value = event.target.value
    setText(value)
    setMention(mentionAt(value, event.target.selectionStart ?? value.length))
    setActive(0)
  }

  // A caret that moves (the arrow keys, a click) can leave the `@word`, or
  // enter another one. An open list follows the caret; a closed list stays
  // closed (the key-up of Esc must not open it again).
  const recheckMention = (event: SyntheticEvent<HTMLTextAreaElement>) => {
    const { value, selectionStart } = event.currentTarget
    const next = mentionAt(value, selectionStart ?? value.length)
    // Another `@word` (or another part of the same one): the first match.
    if (mention && next && (mention.start !== next.start || mention.query !== next.query)) setActive(0)
    setMention((current) => {
      if (current === null || next === null) return null
      return current.start === next.start && current.query === next.query ? current : next
    })
  }

  // The list closes when the focus leaves the field, but not when it moves
  // into the list itself.
  const onBlur = (event: FocusEvent<HTMLTextAreaElement>) => {
    if (event.relatedTarget instanceof Node && listRef.current?.contains(event.relatedTarget)) return
    setMention(null)
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    const composing = event.nativeEvent.isComposing
    if (mention !== null) {
      if (event.key === 'ArrowDown') {
        event.preventDefault()
        setActive((at) => Math.min(at + 1, Math.max(matches.length - 1, 0)))
        return
      }
      if (event.key === 'ArrowUp') {
        event.preventDefault()
        setActive((at) => Math.max(at - 1, 0))
        return
      }
      if (event.key === 'Enter' && !composing && matches[active]) {
        event.preventDefault()
        pick(matches[active])
        return
      }
      if (event.key === 'Escape') {
        event.preventDefault()
        setMention(null)
        return
      }
    }
    // `isComposing`: an IME commits its text with an Enter that must not send.
    if (event.key === 'Enter' && !event.shiftKey && !composing) {
      event.preventDefault()
      send()
    }
  }

  const choose = (action: () => void) => {
    setPlusOpen(false)
    action()
  }

  const onFilePicked = (event: ChangeEvent<HTMLInputElement>) => {
    const files = event.target.files
    if (files && files.length > 0) void uploadOsFiles(Array.from(files))
    event.target.value = ''
  }

  const onDragOver = (event: DragEvent<HTMLFormElement>) => {
    event.preventDefault()
    event.dataTransfer.dropEffect = 'copy'
  }

  const onDrop = (event: DragEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (event.dataTransfer.files.length > 0) {
      void uploadOsFiles(Array.from(event.dataTransfer.files))
      return
    }
    const path = event.dataTransfer.getData(FILE_DRAG_TYPE)
    if (path) addAttachments([path])
  }

  return (
    <form
      ref={formRef}
      className="wc-composer-wrap"
      onDragOver={onDragOver}
      onDrop={onDrop}
      onSubmit={(event) => {
        event.preventDefault()
        send()
      }}
    >
      {mention && (
        <ul
          ref={listRef}
          id={listId}
          className="wc-menu wc-float wc-mention"
          role="listbox"
          aria-label="Project files"
          // A click in the list (a row, its scroll bar) keeps the focus in the field.
          onMouseDown={(event) => event.preventDefault()}
        >
          {/* The rows that are not options say what the list holds. */}
          {index === null && (
            <li role="presentation" className="wc-menu-label">
              Loading…
            </li>
          )}
          {index === 'failed' && (
            <li role="presentation" className="wc-menu-label">
              Couldn&apos;t load the file list.
            </li>
          )}
          {index !== null && index !== 'failed' && matches.length === 0 && (
            <li role="presentation" className="wc-menu-label">
              No file matches.
            </li>
          )}
          {matches.map((path, position) => {
            const { folder, name } = splitPath(path)
            return (
              <li
                key={path}
                id={`${listId}-${position}`}
                role="option"
                aria-selected={position === active}
                className="wc-menu-item"
                title={path}
                onClick={() => pick(path)}
              >
                <span className="wc-mention-name">{name}</span>
                <span className="wc-sub">{folder}</span>
              </li>
            )
          })}
          {index !== null && index !== 'failed' && index.truncated && (
            <li role="presentation" className="wc-menu-label">
              {INDEX_TRUNCATED_NOTE}
            </li>
          )}
        </ul>
      )}
      <div className="wc-composer">
        {attachments.length > 0 && (
          <div className="wc-attachments">
            {attachments.map((path) => (
              <AttachmentChip key={path} path={path} onRemove={() => removeAttachment(path)} />
            ))}
          </div>
        )}
        <textarea
          ref={textareaRef}
          value={text}
          rows={2}
          placeholder="Ask the Assistant"
          aria-label="Message to the Assistant"
          aria-autocomplete="list"
          aria-controls={mention ? listId : undefined}
          aria-activedescendant={mention && matches[active] ? `${listId}-${active}` : undefined}
          onChange={onChange}
          onKeyDown={onKeyDown}
          onKeyUp={recheckMention}
          onSelect={recheckMention}
          onBlur={onBlur}
        />
        <div className="wc-composer-row">
          <div className="wc-menu-anchor" ref={plusRef}>
            <button
              ref={plusButtonRef}
              type="button"
              className="wc-icon-btn"
              aria-label="Add"
              title="Attach a file, upload one, or open the memory"
              aria-haspopup="menu"
              aria-expanded={plusOpen}
              onClick={() => setPlusOpen((value) => !value)}
            >
              <Plus className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            </button>
            {plusOpen && (
              <div
                ref={plusMenuRef}
                className="wc-menu wc-float wc-menu-above"
                role="menu"
                aria-label="Add"
                onKeyDown={(event) =>
                  onMenuKeyDown(event, plusMenuRef.current, (restore) => {
                    setPlusOpen(false)
                    if (restore) plusButtonRef.current?.focus()
                  })
                }
              >
                <button type="button" role="menuitem" className="wc-menu-item" onClick={() => choose(startMention)}>
                  Attach a project file…
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="wc-menu-item"
                  aria-disabled={uploading ? 'true' : undefined}
                  title={uploading ? 'An upload runs now.' : undefined}
                  onClick={() => {
                    if (!uploading) choose(() => fileInputRef.current?.click())
                  }}
                >
                  Upload from this computer…
                </button>
                <button type="button" role="menuitem" className="wc-menu-item" onClick={() => choose(onOpenMemory)}>
                  Open memory
                </button>
              </div>
            )}
          </div>
          <input ref={fileInputRef} type="file" multiple hidden onChange={onFilePicked} aria-label="Upload a file" />
          <ModelPicker onManageModels={onManageModels} />
          <span className="wc-spacer" />
          <ContextMeter />
          {busy ? (
            <button type="button" className="wc-send stop" aria-label="Stop" title="Stop the turn (Esc)" onClick={onCancel}>
              <Square className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            </button>
          ) : (
            <button
              type="submit"
              className="wc-send"
              aria-label="Send"
              title={canSend ? 'Send (Enter)' : 'Choose a model first'}
              disabled={!canSend || sending || !text.trim()}
            >
              <ArrowUp className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            </button>
          )}
        </div>
      </div>
    </form>
  )
}

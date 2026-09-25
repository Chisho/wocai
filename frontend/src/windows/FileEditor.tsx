import { useLayoutEffect, useState } from 'react'
import CodeMirror from '@uiw/react-codemirror'
import { markdown } from '@codemirror/lang-markdown'
import { python } from '@codemirror/lang-python'

import { editorTheme } from './editorTheme'

/**
 * The CodeMirror 6 text pane inside a file window (D8, moved here from the
 * inspector — TASK-056b). Deliberately dumb: it owns the draft text and the
 * Save button, but not the question of whether a new `initial` is safe to
 * adopt — the owning `FileWindow` (D8a) only ever hands this a fresh
 * `initial` once it has decided that's so (a silent background reload, or the
 * text this editor's own save just wrote), so every `initial` change here is
 * adopted unconditionally. A stale-save conflict shows in the window's own
 * `ConflictBar`, not here.
 */
export function FileEditor({
  path,
  initial,
  onSave,
  onDraftChange,
  readOnly = false,
}: {
  path: string
  initial: string
  onSave: (text: string) => Promise<void>
  /** Told on every keystroke (and on every adopted `initial`), so the owning
   *  window always knows the current text and whether it differs from the
   *  last confirmed one — for the stale-save guard and the close confirm. */
  onDraftChange?: (draft: string, dirty: boolean) => void
  /** True for a run folder's file (D8, SPEC §5/§7): no Save button, and
   *  CodeMirror itself refuses edits. */
  readOnly?: boolean
}) {
  const [draft, setDraft] = useState(initial)
  const [saving, setSaving] = useState(false)

  // A new `initial` (or path) replaces the draft — adjusted during render,
  // not in an effect; the effect below only tells the owning window.
  const [source, setSource] = useState({ path, initial })
  if (source.path !== path || source.initial !== initial) {
    setSource({ path, initial })
    setDraft(initial)
  }

  // A layout effect, not a passive one: it runs in the same commit that
  // shows the new text. A passive effect could still be pending when the
  // first keystroke arrives — React flushes it before handling that event —
  // and would then mark the window clean right after the keystroke marked it
  // dirty (the Phase 7 flaky test in `FileWindow.test.tsx`).
  useLayoutEffect(() => {
    onDraftChange?.(initial, false)
    // `onDraftChange` is expected to be stable (the owning window memoizes
    // it) — listed so a path/initial change is never missed, not because its
    // own identity should retrigger this.
  }, [path, initial, onDraftChange])

  const dirty = draft !== initial
  const extensions = path.endsWith('.py') ? [python()] : path.endsWith('.md') ? [markdown()] : []

  const change = (text: string) => {
    setDraft(text)
    onDraftChange?.(text, text !== initial)
  }

  const save = async () => {
    if (readOnly) return
    setSaving(true)
    try {
      await onSave(draft)
    } finally {
      setSaving(false)
    }
  }

  return (
    <div
      className="editor"
      onKeyDown={(e) => {
        if ((e.metaKey || e.ctrlKey) && e.key === 's') {
          e.preventDefault()
          void save()
        }
      }}
    >
      {/* The path is the window's own title; this bar holds only the
          draft's state and Save. */}
      <div className="editor-bar">
        {readOnly ? (
          <span className="editor-state">Read-only: a run wrote this file</span>
        ) : (
          <span className="editor-state dirty">{dirty && '● Unsaved changes'}</span>
        )}
        {!readOnly && (
          <button className="primary" onClick={save} disabled={!dirty || saving}>
            Save
          </button>
        )}
      </div>
      <CodeMirror
        value={draft}
        theme={editorTheme}
        extensions={extensions}
        onChange={change}
        editable={!readOnly}
        height="100%"
      />
    </div>
  )
}

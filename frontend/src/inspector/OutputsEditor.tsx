import { useEffect, useRef, useState } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { OutputEntry } from '../api/runTypes'
import { outputId } from '../canvas/outputs'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { validateOutputs } from './outputsForm'

/** One draft row: an `OutputEntry` plus the bookkeeping the editor itself
 *  needs. `key` is a stable React key across reorders (a plain array index
 *  would reassign a row's identity — and its input's focus — to whatever
 *  moved into that slot). `originalName` is the name this row was CONFIRMED
 *  under on the server, or `null` for a row added and not yet saved; pinning
 *  or clearing a pin (D2) always names that confirmed identity, never a
 *  same-request unsaved rename sitting in `name`, which the server has never
 *  heard of. */
interface DraftEntry extends OutputEntry {
  key: string
  originalName: string | null
}

function toDraft(entries: OutputEntry[]): DraftEntry[] {
  return entries.map((entry) => ({ ...entry, key: entry.name, originalName: entry.name }))
}

function toEntries(draft: DraftEntry[]): OutputEntry[] {
  return draft.map(({ key: _key, originalName: _originalName, ...entry }) => ({
    ...entry,
    name: entry.name.trim(),
  }))
}

let nextNewRowId = 1

/**
 * The output template editor (D2, D9): an ordered list of name + description
 * + pin, add, remove, reorder — all sent back as one PATCH — plus, per row,
 * the current pin and a way to clear it (through the pin route, a separate,
 * immediately-sent edit — D2 keeps pinning "an ordinary, undoable edit of
 * `agent.json`" of its own, never bundled into the template PATCH).
 *
 * `outputs` is live (`AgentSettings` derives it from the canvas view's own
 * Output rows, kept in step by every `canvas.changed` frame) — this used to
 * seed its draft once and ignore every later prop change, which meant a
 * template edited elsewhere (the Assistant, VS Code, another tab) while this
 * pane was open was silently overwritten by whatever was still sitting in
 * the draft (TASK-054 ruling, fixed here per TASK-056b). Now a change is
 * reconciled the same way `FileEditor` reconciles a new `initial`: a clean
 * draft (matching the outputs this editor last knew about) adopts the new
 * template silently; a dirty one shows "Template changed elsewhere" instead,
 * with Reload (discard the draft) or Keep my edits (dismiss the banner — the
 * next Save explicitly overwrites the template with the draft, since the
 * user chose that).
 */
export function OutputsEditor({
  projectId,
  agentId,
  slug,
  outputs,
}: {
  projectId: string
  /** The agent's own canvas node id (`agents/<slug>`) — builds the derived
   *  Output id (`out:<agentId>:<name>`) the pin route takes. */
  agentId: string
  slug: string
  outputs: OutputEntry[]
}) {
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const [draft, setDraft] = useState<DraftEntry[]>(() => toDraft(outputs))
  // One write of `agent.json` at a time from this editor — a template save
  // or a pin clear. `busy` disables the controls; the ref refuses a second
  // call made before that has rendered (a double click).
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const begin = () => {
    if (busyRef.current) return false
    busyRef.current = true
    setBusy(true)
    return true
  }
  const end = () => {
    busyRef.current = false
    setBusy(false)
  }
  const [conflict, setConflict] = useState(false)
  // The last `outputs` this editor reconciled against — not necessarily what
  // is currently on the server if the user chose "Keep my edits": that only
  // dismisses the banner, it does not adopt the new template.
  const baseline = useRef(outputs)
  // Mirrors `draft` for the effect below to read without depending on it —
  // this must run only when the live template itself changes, never on every
  // keystroke.
  const draftRef = useRef(draft)
  useEffect(() => {
    draftRef.current = draft
  }, [draft])

  useEffect(() => {
    const previous = baseline.current
    if (JSON.stringify(previous) === JSON.stringify(outputs)) return
    const wasClean = JSON.stringify(toEntries(draftRef.current)) === JSON.stringify(previous)
    baseline.current = outputs
    if (wasClean) {
      setDraft(toDraft(outputs))
      setConflict(false)
    } else {
      setConflict(true)
    }
  }, [outputs])

  const dirty = JSON.stringify(toEntries(draft)) !== JSON.stringify(outputs)
  const problem = validateOutputs(draft)

  const update = (index: number, patch: Partial<OutputEntry>) =>
    setDraft((rows) => rows.map((row, i) => (i === index ? { ...row, ...patch } : row)))

  const add = () =>
    setDraft((rows) => [
      ...rows,
      { name: '', description: '', pin: null, key: `new-${nextNewRowId++}`, originalName: null },
    ])

  const remove = (index: number) => setDraft((rows) => rows.filter((_, i) => i !== index))

  const move = (from: number, to: number) =>
    setDraft((rows) => {
      const next = [...rows]
      ;[next[from], next[to]] = [next[to], next[from]]
      return next
    })

  const save = () => {
    if (problem || !begin()) return
    const entries = toEntries(draft)
    api
      .updateAgentSettings(projectId, slug, { outputs: entries })
      .then((res) => {
        replaceFromServer(res.project)
        setDraft(toDraft(entries))
        setConflict(false)
        // The `outputs` prop's own update (via the canvas view this save just
        // changed) is still a render away — set the baseline now, from what
        // was actually just written, so that update reconciles as "nothing
        // changed" instead of a spurious conflict against this editor's own
        // save.
        baseline.current = entries
      })
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
      .finally(end)
  }

  const clearPin = (index: number) => {
    const row = draft[index]
    if (!row.originalName || row.pin === null || !begin()) return
    const name = row.originalName
    api
      .pinOutput(projectId, outputId(agentId, name), null)
      .then((res) => {
        // The baseline is the SERVER's template with this one pin cleared —
        // never the draft: the draft may hold unsaved edits in other rows,
        // and a baseline equal to it would make the reconcile effect read
        // those edits as clean and drop them (I-2, Phase 6 review). Set
        // before `replaceFromServer`, so the `outputs` update it causes
        // reconciles as "nothing else changed". A banner already showing
        // stays: clearing a pin settles nothing about the other rows.
        baseline.current = baseline.current.map((entry) =>
          entry.name === name ? { ...entry, pin: null } : entry,
        )
        replaceFromServer(res.project)
        setDraft((rows) => rows.map((r) => (r.key === row.key ? { ...r, pin: null } : r)))
      })
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
      .finally(end)
  }

  const reloadTemplate = () => {
    setDraft(toDraft(outputs))
    baseline.current = outputs
    setConflict(false)
  }

  const keepMyEdits = () => setConflict(false)

  return (
    <div className="agent-settings-outputs">
      <h3 className="agent-settings-heading">Output template</h3>
      {conflict && (
        <div className="conflict-bar" role="alert">
          <p>Template changed elsewhere.</p>
          <div className="conflict-bar-actions">
            <button type="button" onClick={reloadTemplate}>
              Reload
            </button>
            <button type="button" onClick={keepMyEdits}>
              Keep my edits
            </button>
          </div>
        </div>
      )}
      {problem && (
        <div className="inspector-error" role="alert">
          {problem}
        </div>
      )}
      <ul className="settings-list">
        {draft.length === 0 && <li className="settings-empty">No declared outputs yet.</li>}
        {draft.map((entry, index) => (
          <li key={entry.key} className="settings-list-row">
            <input
              data-testid={`output-name-${index}`}
              value={entry.name}
              placeholder="report.md"
              onChange={(event) => update(index, { name: event.target.value })}
            />
            <input
              data-testid={`output-description-${index}`}
              value={entry.description}
              placeholder="One line description"
              onChange={(event) => update(index, { description: event.target.value })}
            />
            <span className="settings-hint" title={entry.pin ? `pinned to run ${entry.pin}` : undefined}>
              {entry.pin ? `📌 ${entry.pin}` : 'latest'}
            </span>
            {entry.pin !== null && entry.originalName !== null && (
              <button type="button" disabled={busy} onClick={() => clearPin(index)}>
                Clear pin
              </button>
            )}
            <button
              type="button"
              aria-label={`Move ${entry.name || `output ${index + 1}`} up`}
              disabled={index === 0}
              onClick={() => move(index, index - 1)}
            >
              ▲
            </button>
            <button
              type="button"
              aria-label={`Move ${entry.name || `output ${index + 1}`} down`}
              disabled={index === draft.length - 1}
              onClick={() => move(index, index + 1)}
            >
              ▼
            </button>
            <button type="button" aria-label={`Remove output ${entry.name || index + 1}`} onClick={() => remove(index)}>
              ×
            </button>
          </li>
        ))}
      </ul>
      <div className="agent-settings-outputs-actions">
        <button type="button" data-testid="output-add" onClick={add}>
          Add output
        </button>
        <button
          type="button"
          className="primary"
          data-testid="output-save"
          disabled={!dirty || problem !== null || busy}
          onClick={save}
        >
          Save output template
        </button>
      </div>
    </div>
  )
}

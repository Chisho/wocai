import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { useAppStore } from '../store/appStore'
import { useHostPathDialogStore } from '../store/hostPathDialogStore'
import { hasHostPath, hostPathProblem, openVscodeLink, vscodeFileUrl } from '../vscode'

/**
 * "Open in VS Code" (D12, SPEC §4/§10): always enabled, everywhere it is
 * placed (the header, the inspector, an agent node's header, a stage row, a
 * file window's title bar, a run row) — there is no disabled state left
 * here.
 *
 * With the host projects path already set, this is exactly the
 * `<a href="vscode://…">` it always was — the browser's own click handling,
 * nothing programmatic. With no path set yet, the first press opens a small
 * dialog anchored to the button instead of a link firing at all: Save
 * re-fetches the app's current settings (so a stale local copy can never
 * clobber a field this dialog never touched), writes back only
 * `host_projects_path` through `PUT /config/app`, updates the shared app
 * store — every other button on the page switches to the direct-link state
 * the moment it does — and finally opens the very link this press asked for
 * (`openVscodeLink`, since there is no real anchor here for the click to
 * have opened already). A later press skips the dialog entirely: the store
 * now holds a path, so the component takes the branch above instead. Only
 * one such dialog is open on the page at a time (`hostPathDialogStore`).
 */
export function OpenInVsCode({
  projectId,
  relpath = '',
  label = 'Open in VS Code',
}: {
  projectId: string
  relpath?: string
  label?: string
}) {
  const host = useAppStore((s) => s.settings?.host_projects_path ?? null)
  const setSettings = useAppStore((s) => s.setSettings)
  const id = useId()
  const open = useHostPathDialogStore((s) => s.openId === id)
  const saving = useHostPathDialogStore((s) => s.openId === id && s.saving)
  const openDialog = useHostPathDialogStore((s) => s.open)
  const closeDialog = useHostPathDialogStore((s) => s.close)
  const setSaving = useHostPathDialogStore((s) => s.setSaving)
  const [draft, setDraft] = useState('')
  const [error, setError] = useState<string | null>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  // Fix round 1, Important: identifies which `save()` attempt a pending
  // promise chain belongs to. Incremented at the start of every attempt and
  // compared again once the chain resolves — a slow attempt that is still in
  // flight when a newer one starts (or finishes) is thereby refused the
  // store update and the link it would otherwise open, even if some future
  // change lets the dialog be reused for a different path while an old
  // request is still outstanding. `saving` alone (a single boolean) cannot
  // tell two such attempts apart; this can.
  const saveTokenRef = useRef(0)

  // A button that unmounts (its row deleted, the project left) takes its
  // dialog with it, so no other button is kept waiting on it.
  useEffect(() => () => closeDialog(id), [closeDialog, id])

  if (hasHostPath(host)) {
    return (
      <a className="vscode-link" href={vscodeFileUrl(host, projectId, relpath)} title={relpath || projectId}>
        {label}
      </a>
    )
  }

  const cancel = () => {
    // Fix round 1, Important: a save in flight can no longer be walked away
    // from — the dialog stays up (and Escape below is a no-op) until it
    // settles, so there is never an abandoned request whose late callback
    // finds the dialog already closed, or reopened for a different path.
    if (saving) return
    closeDialog(id)
    setDraft('')
    setError(null)
    // SPEC §4/D12: keyboard-accessible means Escape/Cancel return focus to
    // where it started, not just close the dialog and strand it.
    buttonRef.current?.focus()
  }

  const save = (event: FormEvent) => {
    event.preventDefault()
    const problem = hostPathProblem(draft)
    if (problem) {
      setError(problem)
      return
    }
    const trimmed = draft.trim()
    const token = ++saveTokenRef.current
    setSaving(id, true)
    setError(null)
    api
      .getAppSettings()
      .then((current) => api.saveAppSettings({ ...current, host_projects_path: trimmed }))
      .then((saved) => {
        if (saveTokenRef.current !== token) return
        setSettings(saved)
        closeDialog(id)
        openVscodeLink(vscodeFileUrl(trimmed, projectId, relpath))
      })
      .catch((failure) => {
        if (saveTokenRef.current !== token) return
        setError(errorMessage(failure, 'Could not save the host projects path'))
      })
      .finally(() => {
        if (saveTokenRef.current === token) setSaving(id, false)
      })
  }

  // Another button's dialog closes, unless its save is in flight — then
  // this press does nothing (`hostPathDialogStore`). This one starts empty.
  const openHere = () => {
    setDraft('')
    setError(null)
    openDialog(id)
  }

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.preventDefault()
      cancel()
    }
  }

  return (
    <span className="vscode-dialog-anchor">
      <button type="button" ref={buttonRef} className="vscode-link vscode-link-button" onClick={openHere}>
        {label}
      </button>
      {open && (
        <div className="vscode-dialog" role="dialog" aria-label="Host projects path" onKeyDown={onKeyDown}>
          <p className="vscode-dialog-hint">
            The host projects path is the folder on this machine that Wocai's <code>./projects</code> folder
            is mounted from — for example <code>D:\Wocai\projects</code> on Windows, or{' '}
            <code>/home/you/wocai/projects</code> elsewhere. It is used only to build{' '}
            <code>vscode://file/…</code> links.
          </p>
          <form onSubmit={save}>
            <label className="settings-field">
              <span>Host projects path</span>
              <input
                autoFocus
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder="D:\Wocai\projects"
              />
            </label>
            {error && (
              <p className="vscode-dialog-error" role="alert">
                {error}
              </p>
            )}
            <div className="vscode-dialog-actions">
              <button type="button" onClick={cancel} disabled={saving}>
                Cancel
              </button>
              <button type="submit" disabled={saving}>
                Save
              </button>
            </div>
          </form>
        </div>
      )}
    </span>
  )
}

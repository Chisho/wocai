import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent } from 'react'
import { createPortal } from 'react-dom'
import { Upload } from 'lucide-react'

import { api, PROJECT_IMPORT_BODY_MAX } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { useProjectsStore } from '../store/projectsStore'
import { useToastStore } from '../store/toastStore'
import { onDialogKeyDown } from '../ui/dialog'
import { importedMessage, importWarning } from './transferText'
import { countScripts, readZipNames } from './zipDirectory'

type Phase =
  | { kind: 'closed' }
  | { kind: 'too_large' }
  | { kind: 'confirm'; file: File; scripts: number | null; failure: string | null }
  | { kind: 'importing'; file: File; scripts: number | null }

/**
 * "Import project…" (SPEC §4, security M5): a button that picks a zip, and a
 * dialog that says what an import means before the upload. An imported
 * project is code from its sender: its scripts run with the reach of every
 * script, so the dialog says so and counts them. The count is a hint read
 * from the zip's directory; the server reads the zip again and refuses what
 * it will not import, and its words show inline. Names in the result come
 * from the sender's zip and are shown as plain text.
 */
export function ImportProjectButton({ onImported }: { onImported: (id: string) => void }) {
  const [phase, setPhase] = useState<Phase>({ kind: 'closed' })
  const openerRef = useRef<HTMLButtonElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const dialogRef = useRef<HTMLDivElement>(null)
  // The number of the file in work: a count that ends after the dialog was
  // closed, or after another file was chosen, is dropped.
  const attemptRef = useRef(0)
  const onImportedRef = useRef(onImported)
  useEffect(() => {
    onImportedRef.current = onImported
  })
  useEffect(
    () => () => {
      attemptRef.current += 1
    },
    [],
  )

  const dismiss = () => {
    attemptRef.current += 1
    setPhase({ kind: 'closed' })
  }

  const choose = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    // The same file can be chosen again after a Cancel.
    event.target.value = ''
    if (!file) return
    const attempt = attemptRef.current + 1
    attemptRef.current = attempt
    if (file.size > PROJECT_IMPORT_BODY_MAX) {
      setPhase({ kind: 'too_large' })
      return
    }
    void readZipNames(file).then((names) => {
      if (attemptRef.current !== attempt) return
      setPhase({ kind: 'confirm', file, scripts: names === null ? null : countScripts(names), failure: null })
    })
  }

  const run = async (file: File, scripts: number | null) => {
    const attempt = attemptRef.current
    setPhase({ kind: 'importing', file, scripts })
    try {
      const view = await api.importProject(file)
      useToastStore.getState().push({ kind: 'info', message: importedMessage(view) })
      // The import is done: a list that cannot load does not stop the open.
      await useProjectsStore.getState().load().catch(() => {})
      if (attemptRef.current === attempt) setPhase({ kind: 'closed' })
      onImportedRef.current(view.id)
    } catch (failure) {
      if (attemptRef.current !== attempt) return
      setPhase({ kind: 'confirm', file, scripts, failure: errorMessage(failure) })
    }
  }

  // Focus: into the dialog on each step, on the safe choice (Cancel or
  // Close), and back on the button when it closes.
  const kind = phase.kind
  const wasOpenRef = useRef(false)
  useEffect(() => {
    if (kind === 'closed') {
      if (wasOpenRef.current) openerRef.current?.focus()
      wasOpenRef.current = false
      return
    }
    wasOpenRef.current = true
    // While the upload runs both buttons are disabled: the dialog itself
    // holds the focus, so its keys still work.
    const dialog = dialogRef.current
    if (kind === 'importing') dialog?.focus()
    else dialog?.querySelector<HTMLElement>('button')?.focus()
  }, [kind])

  const importing = phase.kind === 'importing'

  return (
    <>
      <button ref={openerRef} type="button" className="wc-btn lg" onClick={() => inputRef.current?.click()}>
        <Upload className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
        Import project…
      </button>
      <input
        ref={inputRef}
        type="file"
        hidden
        tabIndex={-1}
        accept=".zip,application/zip"
        data-testid="project-import-input"
        onChange={choose}
      />
      {phase.kind !== 'closed' &&
        createPortal(
          <div className="wc-scrim wc-project-import-scrim">
            <div
              ref={dialogRef}
              className="wc-dialog wc-float wc-project-import"
              role="dialog"
              aria-modal="true"
              aria-labelledby="import-project-title"
              tabIndex={-1}
              onKeyDown={(event) => {
                if (importing) {
                  // The upload cannot be taken back: Escape waits, Tab stays.
                  if (event.key === 'Escape') event.preventDefault()
                  else onDialogKeyDown(event, dialogRef.current, () => {})
                  return
                }
                onDialogKeyDown(event, dialogRef.current, dismiss)
              }}
            >
              <h2 id="import-project-title">Import project</h2>
              {phase.kind === 'too_large' && <p>This file is larger than 264 MiB. Wocai cannot import it.</p>}
              {phase.kind !== 'too_large' && (
                <>
                  <p className="wc-project-import-file">{phase.file.name}</p>
                  <p>{importWarning(phase.scripts)}</p>
                </>
              )}
              {phase.kind === 'importing' && <p role="status">Importing…</p>}
              {phase.kind === 'confirm' && phase.failure !== null && (
                <p role="alert" className="wc-project-import-failure">
                  {phase.failure}
                </p>
              )}
              <div className="wc-actions">
                {phase.kind === 'too_large' ? (
                  <button type="button" className="wc-btn lg" onClick={dismiss}>
                    Close
                  </button>
                ) : (
                  <>
                    <button type="button" className="wc-btn lg" disabled={importing} onClick={dismiss}>
                      Cancel
                    </button>
                    <button
                      type="button"
                      className="wc-btn lg primary"
                      disabled={importing}
                      onClick={() => void run(phase.file, phase.scripts)}
                    >
                      Import
                    </button>
                  </>
                )}
              </div>
            </div>
          </div>,
          document.body,
        )}
    </>
  )
}

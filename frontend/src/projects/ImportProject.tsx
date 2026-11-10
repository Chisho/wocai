import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent } from 'react'
import { createPortal } from 'react-dom'
import { Upload } from 'lucide-react'

import { api, PROJECT_IMPORT_BODY_MAX } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ProjectImportView } from '../api/types'
import { useAppStore } from '../store/appStore'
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
 * project is code from its sender: the dialog says what its scripts can do
 * in the sandbox mode of the app (the mode-off words while the runtime
 * loads) and counts them. The count is a hint read
 * from the zip's directory; the server reads the zip again and refuses what
 * it will not import, and its words show inline. Names in the result come
 * from the sender's zip and are shown as plain text.
 */
export function ImportProjectButton({ onImported }: { onImported: (id: string) => void }) {
  const [phase, setPhase] = useState<Phase>({ kind: 'closed' })
  const sandbox = useAppStore((state) => state.runtime?.sandbox ?? null)
  const openerRef = useRef<HTMLButtonElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const dialogRef = useRef<HTMLDivElement>(null)
  // The number of the file in work: a count that ends after the dialog was
  // closed, or after another file was chosen, is dropped.
  const attemptRef = useRef(0)
  // The request in flight, when an import runs: Stop and unmount abort it.
  const controllerRef = useRef<AbortController | null>(null)
  const onImportedRef = useRef(onImported)
  useEffect(() => {
    onImportedRef.current = onImported
  })
  useEffect(
    () => () => {
      attemptRef.current += 1
      controllerRef.current?.abort()
    },
    [],
  )

  const dismiss = () => {
    attemptRef.current += 1
    setPhase({ kind: 'closed' })
  }

  // The upload cannot be taken back, but it can be stopped. The server may
  // have made the project before the request ended (it removes its staging
  // folder only when the move has not happened), so the list is read again
  // and the toast says what to look for.
  const stop = () => {
    attemptRef.current += 1
    controllerRef.current?.abort()
    controllerRef.current = null
    setPhase({ kind: 'closed' })
    useToastStore.getState().push({
      kind: 'info',
      message: 'The import was stopped. If the project shows in the list, the import had ended.',
    })
    useProjectsStore.getState().load().catch(() => {})
  }

  const choose = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    // The same file can be chosen again after a Cancel.
    event.target.value = ''
    if (!file || controllerRef.current !== null) return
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
    const controller = new AbortController()
    controllerRef.current = controller
    setPhase({ kind: 'importing', file, scripts })
    let view: ProjectImportView
    try {
      view = await api.importProject(file, controller.signal)
    } catch (failure) {
      // A stopped import has no failure to show: Stop closed the dialog.
      if (attemptRef.current !== attempt) return
      controllerRef.current = null
      setPhase({ kind: 'confirm', file, scripts, failure: errorMessage(failure) })
      return
    }
    controllerRef.current = null
    useToastStore.getState().push({ kind: 'info', message: importedMessage(view) })
    // The dialog does not wait for the list: a list that is slow or cannot
    // load does not hold the user, or stop the open.
    if (attemptRef.current === attempt) setPhase({ kind: 'closed' })
    await useProjectsStore.getState().load().catch(() => {})
    onImportedRef.current(view.id)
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
    // While the upload runs, Stop holds the focus (Import is disabled).
    dialogRef.current?.querySelector<HTMLElement>('button')?.focus()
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
              onKeyDown={(event) => {
                // Escape does not end a running upload: Stop does, on purpose.
                if (importing && event.key === 'Escape') {
                  event.preventDefault()
                  event.stopPropagation()
                  return
                }
                onDialogKeyDown(event, dialogRef.current, dismiss)
              }}
            >
              <h2 id="import-project-title">Import project</h2>
              {phase.kind === 'too_large' && <p>This file is larger than 1,032 MiB. Wocai cannot import it.</p>}
              {phase.kind !== 'too_large' && (
                <>
                  <p className="wc-project-import-file">{phase.file.name}</p>
                  <p>{importWarning(phase.scripts, sandbox)}</p>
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
                    <button type="button" className="wc-btn lg" onClick={importing ? stop : dismiss}>
                      {importing ? 'Stop' : 'Cancel'}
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

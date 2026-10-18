import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Download } from 'lucide-react'

import { api, ApiError } from '../api/client'
import type { ProjectExportView } from '../api/types'
import { onDialogKeyDown } from '../ui/dialog'
import { exportFactsLines } from './transferText'

type Phase =
  | { kind: 'closed' }
  | { kind: 'preparing' }
  | { kind: 'ready'; view: ProjectExportView }
  | { kind: 'refused'; message: string; detail: string | null }

/**
 * "Export project" (SPEC §4): an icon button, in a picker row or in the
 * canvas toolbar, that opens a dialog. The server builds the zip first, so
 * the user reads the size, the names left out and the warnings before the
 * download. The download is a plain link to the single-use token URL — a
 * same-origin navigation, which the browser saves itself. A dialog closed
 * before the download gives the slot back; a refusal shows the server's
 * words inline, with only Close.
 */
export function ExportProjectButton({
  projectId,
  variant,
  onOpenChange,
}: {
  projectId: string
  variant: 'row' | 'toolbar'
  /** Called when the dialog opens and when it closes, in the same render as
   *  the change, so the parent can make the screen under it inert. */
  onOpenChange?: (open: boolean) => void
}) {
  const [phase, setPhase] = useState<Phase>({ kind: 'closed' })
  const openerRef = useRef<HTMLButtonElement>(null)
  const dialogRef = useRef<HTMLDivElement>(null)
  // The token that still holds a slot on the server, and the number of the
  // request in flight: a request that answers after its dialog closed is
  // given back at once.
  const tokenRef = useRef<string | null>(null)
  const attemptRef = useRef(0)
  const openRef = useRef(false)
  // True from the mount to the unmount. StrictMode runs an effect's cleanup and
  // setup once on a new button, which can fall after a click that is quick: a
  // request in flight must live through that, so only a real unmount, seen
  // when the answer comes, gives its slot back. The setup tells the parent
  // again that the dialog is open (`openRef`), which the cleanup told it is not.
  const mountedRef = useRef(true)
  const closeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const onOpenChangeRef = useRef(onOpenChange)
  useEffect(() => {
    onOpenChangeRef.current = onOpenChange
  })

  const setOpen = (open: boolean) => {
    if (openRef.current === open) return
    openRef.current = open
    onOpenChangeRef.current?.(open)
  }

  // A slot is best-effort given back: it expires on the server in 10 minutes
  // anyway, so a failed DELETE has nothing to tell the user.
  const giveBack = (token: string) => {
    api.discardExport(token).catch(() => {})
  }

  const dismiss = () => {
    attemptRef.current += 1
    const token = tokenRef.current
    tokenRef.current = null
    if (token) giveBack(token)
    setPhase({ kind: 'closed' })
    setOpen(false)
  }

  const start = () => {
    const attempt = attemptRef.current + 1
    attemptRef.current = attempt
    setPhase({ kind: 'preparing' })
    setOpen(true)
    api.exportProject(projectId).then(
      (view) => {
        if (attemptRef.current !== attempt || !mountedRef.current) {
          giveBack(view.token)
          return
        }
        tokenRef.current = view.token
        setPhase({ kind: 'ready', view })
      },
      (failure: unknown) => {
        if (attemptRef.current !== attempt || !mountedRef.current) return
        if (failure instanceof ApiError) {
          setPhase({ kind: 'refused', message: failure.message, detail: failure.code === 'export_refused' ? failure.detail : null })
        } else {
          setPhase({ kind: 'refused', message: failure instanceof Error ? failure.message : 'The export failed.', detail: null })
        }
      },
    )
  }

  // The download uses the token: nothing to give back. The dialog closes
  // after the click has finished, so the link is still in the page when the
  // browser starts the download.
  const downloaded = () => {
    attemptRef.current += 1
    tokenRef.current = null
    closeTimerRef.current = setTimeout(() => {
      closeTimerRef.current = null
      // A real unmount has told the parent already; a cleanup that StrictMode
      // runs on a live button leaves the timer to close the dialog.
      if (!mountedRef.current) return
      setPhase({ kind: 'closed' })
      setOpen(false)
    }, 0)
  }

  // Leaving the screen with a dialog open gives the slot back too. The cleanup
  // does not change `openRef` and does not stop the close timer: when it is
  // a StrictMode cleanup on a live button, the setup that follows restores
  // what the parent was told, and the timer still closes the dialog.
  useEffect(() => {
    mountedRef.current = true
    if (openRef.current) onOpenChangeRef.current?.(true)
    return () => {
      mountedRef.current = false
      const token = tokenRef.current
      tokenRef.current = null
      if (token) giveBack(token)
      if (openRef.current) onOpenChangeRef.current?.(false)
    }
  }, [])

  // Focus: into the dialog on each step (the primary choice when there is
  // one, else the one button), and back on the opener when it closes. The
  // parent's `inert` is gone in the same commit, so the focus call works.
  const kind = phase.kind
  const wasOpenRef = useRef(false)
  useEffect(() => {
    if (kind === 'closed') {
      if (wasOpenRef.current) openerRef.current?.focus()
      wasOpenRef.current = false
      return
    }
    wasOpenRef.current = true
    const dialog = dialogRef.current
    if (!dialog) return
    const target = kind === 'ready' ? dialog.querySelector<HTMLElement>('a[href]') : dialog.querySelector<HTMLElement>('button')
    target?.focus()
  }, [kind])

  const label = variant === 'row' ? `Export ${projectId}` : 'Export project'

  return (
    <>
      <button ref={openerRef} type="button" className="wc-icon-btn" aria-label={label} title="Export project" onClick={start}>
        <Download className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      </button>
      {phase.kind !== 'closed' &&
        createPortal(
          <div className="wc-scrim wc-export-scrim">
            <div
              ref={dialogRef}
              className="wc-dialog wc-float wc-export"
              role="dialog"
              aria-modal="true"
              aria-labelledby="export-project-title"
              onKeyDown={(event) => onDialogKeyDown(event, dialogRef.current, dismiss)}
            >
              <h2 id="export-project-title">{`Export ${projectId}`}</h2>
              {phase.kind === 'preparing' && <p role="status">Preparing the export…</p>}
              {phase.kind === 'ready' && (
                <ul className="wc-export-facts">
                  {exportFactsLines(phase.view).map((line, index) => (
                    <li key={index}>{line}</li>
                  ))}
                </ul>
              )}
              {phase.kind === 'refused' && (
                <div role="alert" className="wc-export-refusal">
                  <p>{phase.message}</p>
                  {phase.detail && <p className="wc-export-detail">{phase.detail}</p>}
                </div>
              )}
              <div className="wc-actions">
                {phase.kind === 'refused' ? (
                  <button type="button" className="wc-btn lg" onClick={dismiss}>
                    Close
                  </button>
                ) : (
                  <>
                    <button type="button" className="wc-btn lg" onClick={dismiss}>
                      Cancel
                    </button>
                    {phase.kind === 'ready' && (
                      <a className="wc-btn lg primary" href={api.exportUrl(phase.view.token)} download={phase.view.file_name} onClick={downloaded}>
                        Download
                      </a>
                    )}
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

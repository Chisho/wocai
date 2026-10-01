import { useEffect, useRef, useState, type FormEvent } from 'react'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { useRunStore } from '../store/runStore'
import { useShellStore } from '../store/shellStore'
import { splitArgs } from './splitArgs'

/**
 * Starts one script of an agent as a script run (Phase 8C): the user types
 * the arguments on one line, split the way a shell splits them
 * (`splitArgs`). The run then shows in the Runs panel and the Console. A refusal shows
 * here; when the environment is not ready, the Environment panel opens
 * too, because the cause and the fix are there.
 */
export function RunScriptDialog({
  project,
  agent,
  path,
  onClose,
}: {
  project: string
  agent: string
  path: string
  onClose: () => void
}) {
  const upsertRun = useRunStore((s) => s.upsertRun)
  const openPanel = useShellStore((s) => s.openPanel)
  const [text, setText] = useState('')
  const [problem, setProblem] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // Focus goes back where it was when the dialog closes.
  const opener = useRef<HTMLElement | null>(
    document.activeElement instanceof HTMLElement ? document.activeElement : null,
  )
  useEffect(() => {
    const element = opener.current
    return () => {
      if (element?.isConnected) element.focus()
    }
  }, [])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (busy) return
    let args: string[]
    try {
      args = splitArgs(text)
    } catch (failure) {
      setProblem(`The arguments have an ${failure instanceof Error ? failure.message : 'error'}.`)
      return
    }
    setProblem(null)
    setBusy(true)
    api
      .startScriptRun(project, agent, path, args)
      .then((run) => {
        upsertRun(run)
        openPanel('runs')
        onClose()
      })
      .catch((failure: unknown) => {
        setBusy(false)
        setProblem(errorMessage(failure))
        if (failure instanceof ApiError && failure.code === 'environment_not_ready') openPanel('environment')
      })
  }

  // The Settings overlay's pattern (BUG-032): App.tsx makes everything
  // under the dialog `inert` while it is open, so focus cannot leave it;
  // the backdrop shows that the rest cannot be used.
  return (
    <>
      <div className="run-script-backdrop" />
      <div
        className="run-script-dialog"
        role="dialog"
        aria-modal="true"
        aria-label="Run script"
        onKeyDown={(event) => {
          if (event.key !== 'Escape') return
          event.preventDefault()
          onClose()
        }}
      >
        <form onSubmit={submit}>
          <h2>Run script</h2>
          <p className="run-script-path">
            <code>{path}</code>
          </p>
          <p className="settings-hint">
            The script runs in the project environment, in a new run folder of agent {agent}.
          </p>
          <label className="settings-field">
            <span>Arguments</span>
            <input
              type="text"
              value={text}
              autoFocus
              spellCheck={false}
              placeholder='for example: input.csv --limit 10 "a b"'
              onChange={(event) => setText(event.target.value)}
            />
          </label>
          {busy && (
            <p className="settings-hint" role="status">
              Starting… The environment can install first.
            </p>
          )}
          {problem && (
            <p className="settings-problem" role="alert">
              {problem}
            </p>
          )}
          <div className="run-script-actions">
            <button type="button" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="primary" disabled={busy}>
              Run
            </button>
          </div>
        </form>
      </div>
    </>
  )
}

/** The one Run dialog of the app, for the script a "Run" button asked for
 *  (`shellStore.openRunScript`). */
export function RunScriptHost({ projectId }: { projectId: string }) {
  const request = useShellStore((s) => s.runScript)
  const close = useShellStore((s) => s.closeRunScript)
  if (!request) return null
  return (
    <RunScriptDialog
      // A new request starts a new form.
      key={`${request.agent}:${request.path}`}
      project={projectId}
      agent={request.agent}
      path={request.path}
      onClose={close}
    />
  )
}

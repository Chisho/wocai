import { useCallback, useEffect, useRef, useState } from 'react'

import { errorMessage } from '../api/errorMessage'
import type { EnvState, EnvironmentView } from '../api/types'
import { OpenInVsCode } from '../vscode/OpenInVsCode'
import { useOpenWindow } from '../windows/useOpenWindow'
import { useEnvironmentStore } from './environmentStore'

const BADGES: Readonly<Record<EnvState, string>> = {
  ready: 'Ready',
  stale: 'Not synced',
  not_built: 'Not built',
  failed: 'Failed',
  syncing: 'Syncing…',
  missing: 'No requirements.in',
}

const MODES: Readonly<Record<NonNullable<EnvironmentView['live']>, string>> = {
  sync: 'A sync is running.',
  update: 'An update is running.',
  install: 'An install for a run is running.',
}

function hint(view: EnvironmentView): string {
  switch (view.state) {
    case 'ready':
      return 'The environment agrees with requirements.txt. Scripts can run.'
    case 'stale':
      return 'requirements.in changed after the last sync. Sync to set the pins again.'
    case 'not_built':
      return 'The pins are set, but the environment is not built from them. Sync to build it.'
    case 'failed':
      return 'The last sync failed. Its log tells why.'
    case 'syncing':
      return view.live ? MODES[view.live] : 'A sync is running.'
    case 'missing':
      return 'Write the packages the scripts need in environment/requirements.in, one on each line. Then sync.'
  }
}

/**
 * The project's Python environment (Phase 8C), as a shell panel: its
 * state, the two requirements files, Sync and Update, the live log of the
 * sync that runs now, and the logs of the past syncs.
 *
 * Everything shown comes from the server: the view is loaded on mount and
 * when the project changes, and then follows the `environment.changed`
 * and `environment.line` frames (`api/ws.ts`). A sync log is a record: it
 * opens read-only (`windows/paths.ts`) and is deleted here.
 */
export function EnvironmentPanel({ projectId }: { projectId: string }) {
  const view = useEnvironmentStore((s) => s.views[projectId])
  const lines = useEnvironmentStore((s) => s.lines[projectId])
  const load = useEnvironmentStore((s) => s.load)
  const sync = useEnvironmentStore((s) => s.sync)
  const deleteLog = useEnvironmentStore((s) => s.deleteLog)
  const openWindow = useOpenWindow()
  // The last refusal (a load, a Sync, a Delete), shown in the panel: the
  // cause belongs next to the buttons that got it.
  const [problem, setProblem] = useState<string | null>(null)
  const logRef = useRef<HTMLPreElement>(null)

  // The problem is cleared when the answer comes, not before the call:
  // this runs in an effect.
  const reload = useCallback(() => {
    load(projectId).then(
      () => setProblem(null),
      (failure) => setProblem(errorMessage(failure)),
    )
  }, [load, projectId])

  useEffect(() => {
    reload()
  }, [reload])

  // The newest line stays in sight.
  useEffect(() => {
    const element = logRef.current
    if (element) element.scrollTop = element.scrollHeight
  }, [lines])

  const act = (call: Promise<void>) => {
    setProblem(null)
    call.catch((failure) => setProblem(errorMessage(failure)))
  }

  const removeLog = (name: string) => {
    if (!window.confirm(`Delete the log ${name}? It is the record of one sync.`)) return
    act(deleteLog(projectId, name))
  }

  const syncing = view?.state === 'syncing'

  return (
    <section className="env-panel" aria-label="Environment">
      <div className="env-head">
        {view ? (
          <span data-testid="environment-badge" className={`env-badge env-badge-${view.state}`}>
            {BADGES[view.state]}
          </span>
        ) : (
          <span className="settings-hint">Loading…</span>
        )}
        <OpenInVsCode projectId={projectId} relpath="environment" kind="folder" label="Open in VS Code" />
      </div>
      {view && <p className="settings-hint env-hint">{hint(view)}</p>}
      {view?.state === 'failed' && view.last_failed_log && (
        <p className="env-failed">
          <button type="button" className="link" onClick={() => openWindow(view.last_failed_log ?? '')}>
            Open the failed log
          </button>
        </p>
      )}

      <div className="env-actions">
        <button type="button" onClick={() => openWindow(view?.in_path ?? 'environment/requirements.in')}>
          requirements.in
        </button>
        <button type="button" onClick={() => openWindow(view?.txt_path ?? 'environment/requirements.txt')}>
          requirements.txt
        </button>
        <button
          type="button"
          className="primary"
          disabled={!view || syncing}
          title="Set the pins from requirements.in when it changed, and build the environment"
          onClick={() => act(sync(projectId, false))}
        >
          Sync
        </button>
        <button
          type="button"
          disabled={!view || syncing}
          title="Move every pin to the newest version requirements.in allows, and build the environment"
          onClick={() => act(sync(projectId, true))}
        >
          Update
        </button>
      </div>

      {problem && (
        <p className="settings-problem" role="alert">
          {problem}{' '}
          {!view && (
            <button type="button" className="link" onClick={reload}>
              Retry
            </button>
          )}
        </p>
      )}

      <h3 className="env-heading">Live log</h3>
      {lines && lines.length > 0 ? (
        <pre className="env-live-log" data-testid="environment-live-log" ref={logRef}>
          {lines.join('\n')}
        </pre>
      ) : (
        <p className="settings-empty">{syncing ? 'Waiting for the first line…' : 'No sync ran in this session.'}</p>
      )}

      <h3 className="env-heading">Logs</h3>
      <ul className="env-logs">
        {view && view.logs.length === 0 && <li className="settings-empty">No sync has written a log yet.</li>}
        {view?.logs.map((log) => (
          <li key={log.name} className="env-log" data-testid="environment-log">
            <span className="env-log-name" title={log.path}>
              {log.name}
            </span>
            <span className={`run-status run-status-${log.ok ? 'finished' : 'failed'}`}>
              {log.mode} {log.ok ? 'ok' : 'failed'}
            </span>
            <button type="button" onClick={() => openWindow(log.path)}>
              Open
            </button>
            <button type="button" onClick={() => removeLog(log.name)}>
              Delete
            </button>
            <OpenInVsCode projectId={projectId} relpath={log.path} kind="file" label="VS Code" />
          </li>
        ))}
      </ul>
    </section>
  )
}

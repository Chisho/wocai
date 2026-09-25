import { useState } from 'react'

import { api } from '../api/client'
import type { RunView } from '../api/runTypes'
import { useToastStore } from '../store/toastStore'
import { OpenInVsCode } from '../vscode/OpenInVsCode'
import { useOpenWindow } from '../windows/useOpenWindow'

/**
 * Quick links into a run (SPEC §4, TASK-045): the report and log, the run
 * folder's listing — the failed-attempt trail: scratch scripts, dumps, the
 * files the agent wrote before it gave up — and the "Open in VS Code" link
 * straight to the run folder. Every file opens in a file window (D8,
 * TASK-056b), read-only (`isRunFile`, D8) — there is no inline viewer here
 * any more.
 */
export function RunLinks({ projectId, run }: { projectId: string; run: RunView }) {
  const openWindow = useOpenWindow()
  const pushToast = useToastStore((s) => s.push)
  const [entries, setEntries] = useState<string[] | null>(null)
  const folder = `${run.agent_path}/runs/${run.run_id}`

  const listFiles = () => {
    if (entries) {
      setEntries(null)
      return
    }
    api
      .listDir(projectId, folder)
      .then((res) => setEntries(res.entries))
      .catch((failure) =>
        pushToast({
          kind: 'error',
          message: failure instanceof Error ? failure.message : 'Could not list the run folder',
        }),
      )
  }

  return (
    <div className="run-links">
      <button type="button" className="link" onClick={() => openWindow(`${folder}/run-report.md`)}>
        Report
      </button>
      <button type="button" className="link" onClick={() => openWindow(`${folder}/run.log`)}>
        Log
      </button>
      <button type="button" onClick={listFiles}>
        {entries ? 'Hide files' : 'Files'}
      </button>
      <OpenInVsCode projectId={projectId} relpath={folder} kind="folder" label="Open run folder in VS Code" />
      {entries && (
        <ul className="run-files">
          {entries.length === 0 && <li className="settings-empty">The run folder is empty.</li>}
          {entries.map((entry) => (
            <li key={entry}>
              {entry.endsWith('/') ? (
                <span className="run-file-folder">{entry.slice(folder.length + 1)}</span>
              ) : (
                <button type="button" className="link" onClick={() => openWindow(entry)}>
                  {entry.slice(folder.length + 1)}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

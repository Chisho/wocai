import type { RunView } from '../api/runTypes'
import { useFilesStore } from '../files/filesStore'
import { useShellStore } from '../store/shellStore'
import { OpenInVsCode } from '../vscode/OpenInVsCode'
import { useOpenWindow } from '../windows/useOpenWindow'

/**
 * Quick links into a run (SPEC §4): the report and the log in file windows
 * (read-only, `isRecord`), the run folder in the Files panel — the trail of
 * a failed attempt: scratch scripts, dumps, the files the agent wrote —
 * and "Open in VS Code" on the run folder.
 */
export function RunLinks({ projectId, run }: { projectId: string; run: RunView }) {
  const openWindow = useOpenWindow()
  const openFolder = useFilesStore((s) => s.openFolder)
  const openPanel = useShellStore((s) => s.openPanel)
  const folder = `${run.agent_path}/runs/${run.run_id}`

  return (
    <div className="run-links">
      <button type="button" className="link" onClick={() => openWindow(`${folder}/run-report.md`)}>
        Report
      </button>
      <button type="button" className="link" onClick={() => openWindow(`${folder}/run.log`)}>
        Log
      </button>
      <button
        type="button"
        className="link"
        onClick={() => {
          openFolder(folder)
          openPanel('files')
        }}
      >
        Show in Files
      </button>
      <OpenInVsCode projectId={projectId} relpath={folder} kind="folder" label="Open run folder in VS Code" />
    </div>
  )
}

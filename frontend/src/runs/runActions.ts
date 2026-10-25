import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { RunView } from '../api/runTypes'
import { useCanvasStore } from '../store/canvasStore'
import { isWorkflowRun, useRunStore } from '../store/runStore'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'

const LIVE: ReadonlySet<RunView['status']> = new Set(['pending', 'running'])

export function isLiveRun(run: RunView): boolean {
  return LIVE.has(run.status)
}

/** SPEC §5: a run of the workflow — an agent run or a stage run —
 *  continues from the stage that stopped. A script run has no stage: the
 *  user runs it again. */
export function canResume(run: RunView): boolean {
  return isWorkflowRun(run) && (run.status === 'failed' || run.status === 'cancelled' || run.status === 'interrupted')
}

/**
 * Start, resume or cancel. The run in the answer goes into the store at
 * once; the `run.changed` frames come after it. When the environment is
 * not ready for the run (Phase 8C), the Environment panel opens: its state
 * and its failed log are there. The promise it gives back settles when the
 * call has ended, as a success or as a toast; it never rejects.
 */
export function runCall(call: Promise<RunView>): Promise<void> {
  return call
    .then((run) => useRunStore.getState().upsertRun(run))
    .catch((failure) => {
      useToastStore.getState().push({ kind: 'error', message: errorMessage(failure) })
      if (failure instanceof ApiError && failure.code === 'environment_not_ready') useShellStore.getState().openPanel('environment')
    })
}

/**
 * Deletes a run and its folder after a confirmation. SPEC §7: the files of
 * a run are records, and this delete cannot be undone. The server sends no
 * `run.changed` frame for a delete, so the runs are read again.
 */
export function deleteRun(projectId: string, run: RunView): void {
  if (!window.confirm(`Delete run ${run.run_id} and its whole folder? This cannot be undone.`)) return
  api
    .deleteRun(projectId, run.agent, run.run_id)
    .then((res) => {
      useCanvasStore.getState().replaceFromServer(res.project)
      return api.listRuns(projectId)
    })
    .then((result) => useRunStore.getState().replaceRuns(result.runs))
    .catch((failure) => useToastStore.getState().push({ kind: 'error', message: errorMessage(failure) }))
}

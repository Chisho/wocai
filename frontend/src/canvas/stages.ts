import type { RunView } from '../api/runTypes'
import type { NodeView } from '../api/types'

/**
 * An agent node's stage rows, in folder-number order (D1: a stage's `parent`
 * is its agent node id — there is no workflow node of its own). The order
 * lives on disk (the `NN-` prefix of the stage folder), never in
 * `canvas.json` — so this derives from the node list on every render rather
 * than trusting array order.
 */
export function stagesOf(nodes: NodeView[], agentId: string): NodeView[] {
  return nodes
    .filter((node) => node.type === 'stage' && node.parent === agentId)
    .sort((a, b) => stageNumber(a) - stageNumber(b))
}

/** A stage's own folder name (e.g. `20-classify`) — what `RunView.stages[*].folder`
 *  keys its per-run state by, and what `stageNumber` derives its order from. */
export function stageFolder(node: NodeView): string {
  return node.path.split('/').pop() ?? ''
}

/**
 * The leading number of a stage's folder name (e.g. `20` for `20-3d-render`).
 * `split('-')[0]` is safe even when the stage's own slug contains digits or
 * further hyphens: the folder format is always `NN-<slug>`, so the first
 * hyphen is always the one right after the zero-padded number.
 */
export function stageNumber(node: NodeView): number {
  return Number.parseInt(stageFolder(node).split('-')[0], 10)
}

/**
 * What this stage declared through `finish_stage` (D4), as full
 * project-relative paths (`agents/<agent>/runs/<run-id>/<name>`) — the exact
 * shape `RunView.stages[*].outputs` carries. `runs` is the agent's workflow
 * runs, newest first; the run that counts is the newest one with a state of
 * this stage. A stage run (Pass 8) has a state of its one stage only, so the
 * rows of the other stages keep the results of the run before it. Empty
 * when no run has the stage, or when that run hasn't reached (or ever
 * produced anything from) it — never a node of its own, only ever shown on
 * the stage's own row.
 */
export function stageOutputsOf(stage: NodeView, runs: RunView[]): string[] {
  const folder = stageFolder(stage)
  for (const run of runs) {
    const state = run.stages.find((s) => s.folder === folder)
    if (state) return state.outputs
  }
  return []
}

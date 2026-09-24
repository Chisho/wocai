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
 * What this stage declared through `finish_stage` in the given run (D4), as
 * full project-relative paths (`agents/<agent>/runs/<run-id>/<name>`) — the
 * exact shape `RunView.stages[*].outputs` carries. Empty when there is no run
 * yet, or when this run hasn't reached (or ever produced anything from) this
 * stage — never a node of its own, only ever shown on the stage's own row.
 */
export function stageOutputsOf(stage: NodeView, run: RunView | undefined): string[] {
  if (!run) return []
  return run.stages.find((s) => s.folder === stageFolder(stage))?.outputs ?? []
}

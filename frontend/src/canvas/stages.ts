import type { RunView } from '../api/runTypes'
import type { NodeView } from '../api/types'

/**
 * An agent's stage nodes, in folder-number order (D1: a stage's `parent` is
 * its agent node id — there is no workflow node of its own). The order lives
 * on disk (the `NN-` prefix of the stage folder), never in `canvas.json` —
 * so this derives from the node list on every render rather than trusting
 * array order. A stage folder with no node is not here: `stageRows` adds it.
 */
export function stagesOf(nodes: NodeView[], agentId: string): NodeView[] {
  return nodes
    .filter((node) => node.type === 'stage' && node.parent === agentId)
    .sort((a, b) => stageNumber(a) - stageNumber(b))
}

/**
 * One row of an agent's stage list: a stage node, or a stage folder with no
 * node (`stage` is null). A run executes both.
 */
export interface StageRow {
  folder: string
  number: number
  stage: NodeView | null
}

/**
 * An agent's stage rows: `stages` (from `stagesOf`) and the folders of
 * `stages_not_on_canvas`, merged in execution order, the number and then the
 * name of the folder, as the server sorts them.
 */
export function stageRows(stages: NodeView[], notOnCanvas: string[]): StageRow[] {
  const rows: StageRow[] = [
    ...stages.map((stage) => ({ folder: stageFolder(stage), number: stageNumber(stage), stage })),
    ...notOnCanvas.map((folder) => ({ folder, number: folderNumber(folder), stage: null })),
  ]
  return rows.sort((a, b) => a.number - b.number || (a.folder < b.folder ? -1 : a.folder > b.folder ? 1 : 0))
}

/**
 * The order a reorder sends when `folder` swaps with its neighbour in
 * `stageFolders` (`NodeView.stage_folders`: the folders on disk, each exactly
 * once, which is what the server asks for), or null when it cannot: `folder`
 * is at that end of the list, or it is not in the list at all.
 */
export function movedOrder(stageFolders: string[], folder: string, step: -1 | 1): string[] | null {
  const from = stageFolders.indexOf(folder)
  const to = from + step
  if (from < 0 || to < 0 || to >= stageFolders.length) return null
  const order = [...stageFolders]
  ;[order[from], order[to]] = [order[to], order[from]]
  return order
}

/** A stage's own folder name (e.g. `20-classify`) — what `RunView.stages[*].folder`
 *  keys its per-run state by, and what `stageNumber` derives its order from. */
export function stageFolder(node: NodeView): string {
  return node.path.split('/').pop() ?? ''
}

/**
 * The leading number of a stage folder's name (e.g. `20` for `20-3d-render`).
 * `split('-')[0]` is safe even when the stage's own slug contains digits or
 * further hyphens: the folder format is always `NN-<slug>`, so the first
 * hyphen is always the one right after the zero-padded number.
 */
export function folderNumber(folder: string): number {
  return Number.parseInt(folder.split('-')[0], 10)
}

export function stageNumber(node: NodeView): number {
  return folderNumber(stageFolder(node))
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

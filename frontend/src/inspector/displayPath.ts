import type { NodeType } from '../api/types'
import type { PathKind } from '../vscode'

/**
 * The path the inspector header shows, and the one it opens in VS Code
 * (D2, SPEC §12): for every node type but Output, that's `path` itself. An
 * Output's own `path` is the `agent.json` that *declares* its template entry
 * — never the file the Output stands for — so its header instead shows and
 * opens `resolved_path`, the run file the pin (or the latest successful run)
 * resolves it to. A placeholder Output — no run has produced it yet — has no
 * `resolved_path`, so this returns `null`: nothing to show, nothing to open.
 */
export function displayPathFor(node: { type: NodeType; path: string; resolved_path: string | null }): string | null {
  return node.type === 'output' ? node.resolved_path : node.path
}

/**
 * The actual FILE a node's "Open" button opens in a file window (D8/D9) —
 * distinct from `displayPathFor` above, which for an agent or a stage names
 * their *folder* (right for "Open in VS Code", wrong for a window, which
 * needs a file to read). An agent's is `soul.md`, a stage's `rules.md`
 * (SPEC §3: exactly one of each per object); input and script already name a
 * file directly; an Output is `resolved_path`, `null` for a placeholder —
 * nothing produced yet, nothing to open.
 */
export function primaryFilePath(node: {
  type: NodeType
  path: string
  resolved_path: string | null
}): string | null {
  switch (node.type) {
    case 'agent':
      return `${node.path}/soul.md`
    case 'stage':
      return `${node.path}/rules.md`
    case 'output':
      return node.resolved_path
    default:
      return node.path
  }
}

/** Whether `displayPathFor(node)` names a folder or a file, for "Open in VS
 *  Code" (Phase 8A): an agent and a stage name their folder; an input, a
 *  script and an Output name a file. */
export function vscodeKindFor(type: NodeType): PathKind {
  return type === 'agent' || type === 'stage' ? 'folder' : 'file'
}

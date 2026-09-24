import type { OutputEntry } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { parseRunPath } from '../runPath'

/**
 * An agent's docked Output rows, in template order (SPEC §2, D2): the server
 * appends one `NodeView` per output-template entry right after its agent
 * node, in template order — `canvas.json` stores no Output node, so unlike
 * `stagesOf` there is no folder number to re-derive an order from. The array
 * order the server already sent is the order to show.
 */
export function outputsOf(nodes: NodeView[], agentId: string): NodeView[] {
  return nodes.filter((node) => node.type === 'output' && node.parent === agentId)
}

const OUTPUT_ID_PREFIX = 'out:'

/**
 * (agent node id, template name) for a derived Output id, else `null` —
 * mirrors the server's `parse_output_id` (`store/canvas.py`). Node ids hold
 * no colon, so the first one after the prefix splits it. Used to find the
 * owning agent of a Output id even when the entry itself no longer has a
 * `NodeView` — a chain edge whose source names a template entry the user
 * removed (D2, SPEC §12: shown broken, never repaired).
 */
export function parseOutputId(id: string): { agent: string; name: string } | null {
  if (!id.startsWith(OUTPUT_ID_PREFIX)) return null
  const rest = id.slice(OUTPUT_ID_PREFIX.length)
  const sep = rest.indexOf(':')
  if (sep <= 0 || sep === rest.length - 1) return null
  return { agent: rest.slice(0, sep), name: rest.slice(sep + 1) }
}

/** The inverse of `parseOutputId` — mirrors the server's `output_id`
 *  (`store/canvas.py`). The pin route (`POST /outputs/pin`) takes this id in its body,
 *  so anything that wants to pin or clear a pin by (agent, name) alone — the
 *  output template editor (`OutputsEditor`) — builds it here rather than
 *  hand-formatting the same string twice. */
export function outputId(agentNodeId: string, name: string): string {
  return `${OUTPUT_ID_PREFIX}${agentNodeId}:${name}`
}

/**
 * The output-template `name` a run file's project-relative path would use:
 * everything after `agents/<agent>/runs/<run-id>/` (the shape `tools.py`'s
 * `_run_prefix` enforces on every `finish_stage` output). A template name may
 * itself contain `/` (D2), so this keeps the whole remainder rather than just
 * the file's own basename. `null` if the path isn't shaped like a run file at
 * all. Used both to offer "promote to template" from a stage's declared
 * outputs (D4) and, in `OutputPin`, to match a run's declared outputs against
 * one template entry precisely — a plain suffix check would also match a
 * nested file that merely ends with the same tail.
 */
export function nameInRun(path: string): string | null {
  const parsed = parseRunPath(path)
  if (!parsed || parsed.rest.length === 0) return null
  return parsed.rest.join('/')
}

/**
 * The current output template, as `UpdateAgentSettings` expects it, read back
 * off the derived Output rows themselves rather than a separate settings
 * fetch (D2): each carries its template entry's `name` (as `label`),
 * `description` and `pin` verbatim. Shared by "promote to template"
 * (`AgentNode.tsx`) and `OutputsEditor`'s own live baseline (TASK-056b) — the
 * canvas view already IS the current template, kept in step by every
 * `canvas.changed` frame, so neither reads `agent.json` a second time.
 */
export function templateFromOutputNodes(outputs: NodeView[]): OutputEntry[] {
  return outputs.map((output) => ({
    name: output.label,
    description: output.description ?? '',
    pin: output.pin ?? null,
  }))
}

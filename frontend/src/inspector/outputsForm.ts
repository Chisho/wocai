// Mirrors `RUNTIME_OWNED` (`store/runstate.py`): a run's own record, never
// something an agent's output template can name (D2's server-side check is
// authoritative regardless — this is only the same feedback shown early).
const RUNTIME_OWNED_FOLDED = new Set(['run.json', 'run-report.md', 'run.log'])

/**
 * The first problem with a draft output template, or `null` if it would save
 * (mirrors `OutputEntry._run_relative` and `AgentSettings._unique_names`,
 * `store/commands/agents.py`): every name non-empty, none of them the
 * runtime's own record, no two of them the same name once case-folded (a
 * Windows bind mount makes `Report.md` and `report.md` one file — JS has no
 * `casefold()`, Python's own name for this; `toLowerCase()` is the same fold
 * for the ASCII names that matters for here).
 */
export function validateOutputs(entries: { name: string }[]): string | null {
  const seen = new Set<string>()
  for (const entry of entries) {
    const name = entry.name.trim()
    if (!name) return 'Every output needs a file name.'
    const folded = name.toLowerCase()
    if (RUNTIME_OWNED_FOLDED.has(folded)) {
      return `${name} is the runtime's own record, not something an agent delivers.`
    }
    if (seen.has(folded)) return `The output template names ${JSON.stringify(name)} twice.`
    seen.add(folded)
  }
  return null
}

/**
 * A project-relative path's parse into (agent, run id, the rest) when it
 * names something inside one agent's run folder
 * (`agents/<agent>/runs/<run-id>/...`, SPEC §5, §7) — the one shape
 * `canvas/outputs.ts`'s `nameInRun`, `canvas/unplaced.ts`'s `runFileEntry`
 * and `windows/paths.ts`'s `isRunFile` each used to parse separately, with
 * three near-identical `path.split('/')` checks that had quietly drifted
 * apart on how much of the tail they required (fix round 1, optional
 * consolidation). `rest` is every segment after the run id — possibly empty,
 * for the run folder's own root — so a template name that itself holds a
 * `/` (D2) round-trips whole rather than being read as a single segment.
 */
export interface RunPath {
  agent: string
  runId: string
  rest: string[]
}

/**
 * `null` for anything that is not `agents/<agent>/runs/<run-id>` or deeper —
 * a project's `files/` entries, an agent's `soul.md`/`workspace/`, a stage's
 * `workflow/` folder, and so on.
 */
export function parseRunPath(path: string): RunPath | null {
  const parts = path.split('/')
  if (parts.length < 4 || parts[0] !== 'agents' || parts[2] !== 'runs') return null
  return { agent: parts[1], runId: parts[3], rest: parts.slice(4) }
}

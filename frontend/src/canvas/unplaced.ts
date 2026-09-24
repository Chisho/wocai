import { parseRunPath } from '../runPath'

/**
 * An unplaced path that names a file inside one agent's latest run folder
 * (D5): `agents/<agent>/runs/<run-id>/<name>`. `PlaceFile` refuses these — a
 * run's own file has no node of its own — so the tray offers "promote to
 * template" instead of drag-to-place, appending `name` to that agent's
 * output template. A `files/` entry (or anything else) still drags onto the
 * canvas as before.
 *
 * Deliberately narrower than `canvas/outputs.ts`'s `nameInRun`: this refuses
 * a nested path (more than one segment after the run id) rather than joining
 * it back into one name — a known limitation (an output template name that
 * itself holds a `/`, D2, shows up in the tray as an ordinary unplaced file
 * with no "Promote to template" button, since a flat name is all this reads).
 */
export function runFileEntry(path: string): { agent: string; name: string } | null {
  const parsed = parseRunPath(path)
  if (!parsed || parsed.rest.length !== 1) return null
  return { agent: parsed.agent, name: parsed.rest[0] }
}

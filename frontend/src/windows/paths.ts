import { parseRunPath } from '../runPath'

/**
 * A file inside a run folder (`agents/<agent>/runs/<run-id>/...`, SPEC §5/§7)
 * is a record of something that happened — its window opens read-only,
 * whether it got there through a stage's declared outputs (D4), a docked
 * Output (D2/D3), the unplaced tray (D5), or a run link. Broader than
 * `canvas/outputs.ts`'s `nameInRun` or `canvas/unplaced.ts`'s `runFileEntry`
 * on purpose: a window only needs to know *whether* to open read-only, at
 * any depth (a template name may itself hold a `/`, D2) — including the run
 * folder's own root, which has no file of its own but is never editable
 * either.
 */
export function isRunFile(path: string): boolean {
  return parseRunPath(path) !== null
}

/**
 * A sync log (`environment/logs/<name>`, Phase 8C) is a record of a sync,
 * as a run file is of a run: its window opens read-only, and the
 * Environment panel deletes it. `requirements.in` and `requirements.txt`
 * stay editable: a human may edit the pins by hand.
 */
export function isEnvironmentLog(path: string): boolean {
  return /^environment\/logs\/[^/]+/.test(path)
}

/**
 * The agent a `.py` file belongs to when it is under `agents/<agent>/` —
 * the scripts a script run can start (Phase 8C). Null for any other path.
 */
export function scriptAgent(path: string): string | null {
  const match = /^agents\/([^/]+)\/.+\.py$/.exec(path)
  return match ? match[1] : null
}

/** The four raster types the raw-file route serves (D8/D8a, SPEC §4, §11) —
 *  by extension here, so a window can decide which pane to render without a
 *  round trip; the route itself still sniffs the bytes and refuses (415)
 *  anything that isn't really one of these. */
const IMAGE_EXTENSIONS = new Set(['png', 'jpg', 'jpeg', 'gif', 'webp'])

export function isImagePath(path: string): boolean {
  const dot = path.lastIndexOf('.')
  if (dot < 0) return false
  return IMAGE_EXTENSIONS.has(path.slice(dot + 1).toLowerCase())
}

/** A path's file name and the folder that holds it (no trailing slash; empty
 *  at the project's root) — a window's title shows the name first and the
 *  folder dimmed after it, so a long path never hides which file it is. */
export function splitPath(path: string): { folder: string; name: string } {
  const slash = path.lastIndexOf('/')
  return slash < 0 ? { folder: '', name: path } : { folder: path.slice(0, slash), name: path.slice(slash + 1) }
}

/** A Markdown file: its window opens rendered (MarkdownViewer.md). */
export function isMarkdownPath(path: string): boolean {
  return /\.md$/i.test(path)
}

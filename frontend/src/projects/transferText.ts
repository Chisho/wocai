import type { ProjectExportView } from '../api/types'
import { formatSize } from '../files/format'

/** What an export leaves out (SPEC §4 "Export project"), or null when it
 *  leaves nothing out. The export and the import share these words. */
export function leftOutNote(count: number): string | null {
  if (count <= 0) return null
  if (count === 1) {
    return '1 name is left out: a name that starts with a dot, a __pycache__ folder, a temp file, a link or a name the app cannot use.'
  }
  return `${count} names are left out: names that start with a dot, __pycache__ folders, temp files, links and names the app cannot use.`
}

/** The facts the user reads before the download: the size, then the
 *  left-out note, then each warning of the server. */
export function exportFactsLines(view: ProjectExportView): string[] {
  const lines = [
    `Size: ${formatSize(view.zip_bytes)} (${view.files} files, ${formatSize(view.content_bytes)} before compression)`,
  ]
  const note = leftOutNote(view.left_out)
  if (note) lines.push(note)
  lines.push(...view.warnings)
  return lines
}

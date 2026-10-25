import type { ProjectExportView, ProjectImportView } from '../api/types'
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
    `Size: ${formatSize(view.zip_bytes)} (${view.files} ${view.files === 1 ? 'file' : 'files'}, ${formatSize(view.content_bytes)} before compression)`,
  ]
  const note = leftOutNote(view.left_out)
  if (note) lines.push(note)
  lines.push(...view.warnings)
  return lines
}

/** The warning above the Import button (SPEC §4 "Import project…"): an
 *  imported project is code from its sender. `scripts` is null when the
 *  directory of the zip could not be read. */
export function importWarning(scripts: number | null): string {
  const count = scripts === null ? 'Wocai could not count the scripts in this file.' : `This file holds ${scripts} ${scripts === 1 ? 'script' : 'scripts'}.`
  return `An imported project is code from its sender. When it runs, its scripts can read and change your other projects and reach the internet. ${count} Import it only from a person you trust.`
}

/** The toast after an import: the name of the new project, then what each
 *  agent has for a model. The names are the sender's: plain text only. */
export function importedMessage(view: ProjectImportView): string {
  const parts = [`Imported as "${view.id}".`]
  for (const { agent, model, configured } of view.agents) {
    if (model === null) parts.push(`${agent}: no model is chosen.`)
    else if (configured) parts.push(`${agent} uses ${model}.`)
    else parts.push(`${agent}: model "${model}" is not configured; choose a model in its settings.`)
  }
  return parts.join(' ')
}

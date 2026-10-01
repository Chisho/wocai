import type { ImportUpload } from '../api/types'

/** The drag type of a project file that the user drags from the Files
 *  panel. The data is its project-relative path. */
export const FILE_DRAG_TYPE = 'application/x-wocai-file'

// The caps of one import (R9). The server applies them too
// (`api/files.py`). The panel checks them first, so it does not send a large
// drop that the server will refuse.
export const IMPORT_FILE_MAX_BYTES = 104_857_600
export const IMPORT_TOTAL_MAX_BYTES = 268_435_456
export const IMPORT_MAX_FILES = 1_000

const MIB = 1_048_576

/** The files from a file picker: each file goes in with its own name. */
export function filesToUploads(files: File[]): ImportUpload[] {
  return files.map((file) => ({ file, path: file.name }))
}

/**
 * The files of a drop. A dropped folder keeps its structure (`notes/a.md`,
 * `notes/sub/b.md`). This function reads the drop before its first `await`,
 * because the browser empties a `DataTransfer` when the drop event ends.
 * When the browser gives no file-system entries, the plain file list is
 * used.
 */
export function collectDroppedFiles(data: DataTransfer): Promise<ImportUpload[]> {
  const files = Array.from(data.files)
  const entries = Array.from(data.items ?? [])
    .filter((item) => item.kind === 'file')
    .map((item) => (typeof item.webkitGetAsEntry === 'function' ? item.webkitGetAsEntry() : null))
  if (entries.length === 0 || entries.some((entry) => entry === null)) {
    return Promise.resolve(filesToUploads(files))
  }
  return walkAll(entries as FileSystemEntry[])
}

async function walkAll(entries: FileSystemEntry[]): Promise<ImportUpload[]> {
  const uploads: ImportUpload[] = []
  for (const entry of entries) await walk(entry, '', uploads)
  return uploads
}

async function walk(entry: FileSystemEntry, folder: string, uploads: ImportUpload[]): Promise<void> {
  const path = folder ? `${folder}/${entry.name}` : entry.name
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject))
    uploads.push({ file, path })
    return
  }
  if (!entry.isDirectory) return
  const reader = (entry as FileSystemDirectoryEntry).createReader()
  // `readEntries` gives a part of the folder at each call, and an empty
  // list at the end.
  for (;;) {
    const batch = await new Promise<FileSystemEntry[]>((resolve, reject) => reader.readEntries(resolve, reject))
    if (batch.length === 0) return
    for (const child of batch) await walk(child, path, uploads)
  }
}

/** Why an import cannot go, or null when it is in the caps. */
export function checkImportCaps(uploads: ImportUpload[]): string | null {
  if (uploads.length === 0) return 'The drop holds no files.'
  if (uploads.length > IMPORT_MAX_FILES) {
    return (
      `An import takes at most ${IMPORT_MAX_FILES.toLocaleString('en-US')} files. ` +
      `This one has ${uploads.length.toLocaleString('en-US')}.`
    )
  }
  const large = uploads.find(({ file }) => file.size > IMPORT_FILE_MAX_BYTES)
  if (large) {
    const cap = IMPORT_FILE_MAX_BYTES / MIB
    return `${large.path} is larger than ${cap} MiB. An import takes files up to ${cap} MiB.`
  }
  const total = uploads.reduce((sum, { file }) => sum + file.size, 0)
  if (total > IMPORT_TOTAL_MAX_BYTES) {
    return `This import is larger than ${IMPORT_TOTAL_MAX_BYTES / MIB} MiB. Import fewer files at a time.`
  }
  return null
}

/**
 * The files that the server gave a new name, or null when there are none.
 * `renamed` maps each WRITTEN path to the path that was asked for (Task 4):
 * two files of one import can ask for the same path.
 */
export function renamedMessage(renamed: Record<string, string>): string | null {
  const pairs = Object.entries(renamed)
  if (pairs.length === 0) return null
  return `Renamed: ${pairs.map(([written, asked]) => `${asked} → ${written}`).join(', ')}.`
}

/** The toast after an import into the folder `into`. */
export function importedMessage(count: number, into: string, renamed: Record<string, string>): string {
  const head = `Imported ${count} file${count === 1 ? '' : 's'} into ${into}/.`
  const names = renamedMessage(renamed)
  return names ? `${head} ${names}` : head
}

import { describe, expect, it } from 'vitest'

import {
  IMPORT_FILE_MAX_BYTES,
  IMPORT_MAX_FILES,
  checkImportCaps,
  collectDroppedFiles,
  filesToUploads,
  importedMessage,
  renamedMessage,
} from './transfer'

const sized = (name: string, size: number): File => {
  const file = new File(['x'], name)
  Object.defineProperty(file, 'size', { value: size })
  return file
}

/** A DataTransfer as a desktop folder drop gives it: one directory entry. */
function folderDrop(): DataTransfer {
  const a = new File(['a'], 'a.md')
  const b = new File(['b'], 'b.md')
  const fileEntry = (file: File) => ({ isFile: true, isDirectory: false, name: file.name, file: (ok: (f: File) => void) => ok(file) })
  const sub = {
    isFile: false,
    isDirectory: true,
    name: 'sub',
    createReader: () => {
      let done = false
      return { readEntries: (ok: (e: unknown[]) => void) => { ok(done ? [] : [fileEntry(b)]); done = true } }
    },
  }
  const notes = {
    isFile: false,
    isDirectory: true,
    name: 'notes',
    createReader: () => {
      let done = false
      return { readEntries: (ok: (e: unknown[]) => void) => { ok(done ? [] : [fileEntry(a), sub]); done = true } }
    },
  }
  return {
    files: [] as unknown as FileList,
    items: [{ kind: 'file', webkitGetAsEntry: () => notes }],
  } as unknown as DataTransfer
}

describe('collectDroppedFiles', () => {
  it('keeps the structure of a dropped folder', async () => {
    const uploads = await collectDroppedFiles(folderDrop())
    expect(uploads.map((u) => u.path)).toEqual(['notes/a.md', 'notes/sub/b.md'])
  })

  it('takes the plain file list when the browser gives no entries', async () => {
    const file = new File(['x'], 'data.csv')
    const data = { files: [file], items: [{ kind: 'file' }] } as unknown as DataTransfer
    expect(await collectDroppedFiles(data)).toEqual([{ file, path: 'data.csv' }])
  })
})

describe('checkImportCaps (R9)', () => {
  it('says nothing for an import in the caps', () => {
    expect(checkImportCaps(filesToUploads([sized('a.csv', 10)]))).toBeNull()
  })

  it('refuses an empty drop, too many files, a file too large and a total too large', () => {
    expect(checkImportCaps([])).toBe('The drop holds no files.')
    const many = filesToUploads(Array.from({ length: IMPORT_MAX_FILES + 1 }, (_, i) => sized(`f${i}`, 1)))
    expect(checkImportCaps(many)).toBe('An import takes at most 1,000 files. This one has 1,001.')
    expect(checkImportCaps(filesToUploads([sized('big.zip', IMPORT_FILE_MAX_BYTES + 1)]))).toBe(
      'big.zip is larger than 100 MiB. An import takes files up to 100 MiB.',
    )
    const three = filesToUploads([1, 2, 3].map((i) => sized(`p${i}.bin`, IMPORT_FILE_MAX_BYTES)))
    expect(checkImportCaps(three)).toBe('This import is larger than 256 MiB. Import fewer files at a time.')
  })
})

describe('the import messages', () => {
  it('names each renamed file', () => {
    expect(renamedMessage({})).toBeNull()
    // The server maps each written path to the path that was asked for.
    expect(renamedMessage({ 'files/notes (2).md': 'files/notes.md', 'files/notes (3).md': 'files/notes.md' })).toBe(
      'Renamed: files/notes.md → files/notes (2).md, files/notes.md → files/notes (3).md.',
    )
  })

  it('says how many files went where', () => {
    expect(importedMessage(1, 'files', {})).toBe('Imported 1 file into files/.')
    expect(importedMessage(3, 'files/notes', { 'files/notes/a (2).md': 'files/notes/a.md' })).toBe(
      'Imported 3 files into files/notes/. Renamed: files/notes/a.md → files/notes/a (2).md.',
    )
  })
})

/**
 * The names in a zip, read from its central directory (Pass 5, security M5).
 * Wocai counts the scripts of a file before the upload, so the user reads the
 * number in the warning. It is a hint, not a check: the server reads the zip
 * again with the same limits and is the authority. This reader therefore
 * reads only the tail of the file and the directory, never an entry, and
 * gives null — never throws — for anything it does not trust: no end record,
 * a spanned archive, too many entries, a directory over 8 MiB, offsets
 * outside the file, a damaged record.
 */

const EOCD_SIGNATURE = 0x06054b50
const EOCD_SIZE = 22
const MAX_COMMENT = 0xffff
const LOCATOR_SIGNATURE = 0x07064b50
const LOCATOR_SIZE = 20
const ZIP64_SIGNATURE = 0x06064b50
const ZIP64_SIZE = 56
const ENTRY_SIGNATURE = 0x02014b50
const ENTRY_SIZE = 46
const UTF8_FLAG = 0x0800

/** The server's limits (`transfer_format.py`). */
const MAX_ENTRIES = 10_000
const MAX_DIRECTORY_BYTES = 8_388_608

// FileReader, not `Blob.arrayBuffer()`: both read a slice, and the reader
// also works where a Blob has no `arrayBuffer` (the test DOM).
function bytesOf(blob: Blob, start: number, end: number): Promise<DataView> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(new DataView(reader.result as ArrayBuffer))
    reader.onerror = () => reject(reader.error)
    reader.readAsArrayBuffer(blob.slice(start, end))
  })
}

/** A 64-bit field as a number; a value over 2^53 is as good as infinity here. */
function u64(view: DataView, at: number): number {
  return Number(view.getBigUint64(at, true))
}

function nameOf(view: DataView, at: number, length: number, utf8: boolean): string {
  const bytes = new Uint8Array(view.buffer, view.byteOffset + at, length)
  if (utf8) return new TextDecoder('utf-8').decode(bytes)
  let text = ''
  for (const byte of bytes) text += String.fromCharCode(byte)
  return text
}

/**
 * The entry names of `blob`, or null when it is not a zip that Wocai reads.
 * A name is decoded as UTF-8 when flag bit 11 is set, else as ASCII.
 */
export async function readZipNames(blob: Blob): Promise<string[] | null> {
  try {
    const size = blob.size
    if (size < EOCD_SIZE) return null
    const tailSize = Math.min(size, EOCD_SIZE + MAX_COMMENT)
    const tailStart = size - tailSize
    const tail = await bytesOf(blob, tailStart, size)
    let at = -1
    for (let i = tailSize - EOCD_SIZE; i >= 0; i -= 1) {
      if (tail.getUint32(i, true) === EOCD_SIGNATURE) {
        at = i
        break
      }
    }
    // The last signature is the record only when its comment reaches the end
    // of the file exactly (the signature can stand in a comment).
    if (at < 0 || at + EOCD_SIZE + tail.getUint16(at + 20, true) !== tailSize) return null
    let disk = tail.getUint16(at + 4, true)
    let directoryDisk = tail.getUint16(at + 6, true)
    let entriesHere = tail.getUint16(at + 8, true)
    let entries = tail.getUint16(at + 10, true)
    let directorySize = tail.getUint32(at + 12, true)
    let directoryOffset = tail.getUint32(at + 16, true)
    let boundary = tailStart + at
    let hasZip64 = false

    const locatorAt = boundary - LOCATOR_SIZE
    if (locatorAt >= 0) {
      const locator = await bytesOf(blob, locatorAt, boundary)
      if (locator.getUint32(0, true) === LOCATOR_SIGNATURE) {
        const recordAt = u64(locator, 8)
        if (locator.getUint32(4, true) !== 0 || locator.getUint32(16, true) > 1) return null
        if (recordAt !== locatorAt - ZIP64_SIZE) return null
        const record = await bytesOf(blob, recordAt, locatorAt)
        if (record.getUint32(0, true) !== ZIP64_SIGNATURE || u64(record, 4) + 12 !== ZIP64_SIZE) return null
        disk = record.getUint32(16, true)
        directoryDisk = record.getUint32(20, true)
        entriesHere = u64(record, 24)
        entries = u64(record, 32)
        directorySize = u64(record, 40)
        directoryOffset = u64(record, 48)
        boundary = recordAt
        hasZip64 = true
      }
    }

    if (disk !== 0 || directoryDisk !== 0 || entriesHere !== entries) return null
    if (entries > MAX_ENTRIES || directorySize > MAX_DIRECTORY_BYTES) return null
    if (hasZip64 ? directoryOffset + directorySize !== boundary : directoryOffset + directorySize > boundary) return null

    // The directory ends at the record, as the server reads it.
    const directory = await bytesOf(blob, boundary - directorySize, boundary)
    const names: string[] = []
    let position = 0
    while (position < directorySize) {
      if (directorySize - position < ENTRY_SIZE || directory.getUint32(position, true) !== ENTRY_SIGNATURE) return null
      const utf8 = (directory.getUint16(position + 8, true) & UTF8_FLAG) !== 0
      const nameLength = directory.getUint16(position + 28, true)
      const extraLength = directory.getUint16(position + 30, true)
      const commentLength = directory.getUint16(position + 32, true)
      const next = position + ENTRY_SIZE + nameLength + extraLength + commentLength
      if (next > directorySize || names.length >= MAX_ENTRIES) return null
      names.push(nameOf(directory, position + ENTRY_SIZE, nameLength, utf8))
      position = next
    }
    return names.length === entries ? names : null
  } catch {
    return null
  }
}

/**
 * How many scripts the zip holds: the names under the root folder of the
 * export that end with `.py`, in any case. A name with no folder (the
 * manifest) and a folder entry do not count.
 */
export function countScripts(names: string[]): number {
  return names.filter((name) => name.includes('/') && !name.endsWith('/') && name.toLowerCase().endsWith('.py')).length
}

import { describe, expect, it } from 'vitest'

import { countScripts, readZipNames } from './zipDirectory'

/** A stored zip with empty entries: local headers, the central directory and
 *  the end record. `utf8` sets flag bit 11. */
function storedZip(names: string[], options: { utf8?: boolean; comment?: string } = {}): Blob {
  const encoder = new TextEncoder()
  const flags = options.utf8 ? 0x0800 : 0
  const locals: Uint8Array[] = []
  const centrals: Uint8Array[] = []
  let offset = 0
  for (const name of names) {
    const nameBytes = encoder.encode(name)
    const local = new Uint8Array(30 + nameBytes.length)
    const localView = new DataView(local.buffer)
    localView.setUint32(0, 0x04034b50, true)
    localView.setUint16(4, 10, true)
    localView.setUint16(6, flags, true)
    localView.setUint16(26, nameBytes.length, true)
    local.set(nameBytes, 30)
    const central = new Uint8Array(46 + nameBytes.length)
    const view = new DataView(central.buffer)
    view.setUint32(0, 0x02014b50, true)
    view.setUint16(4, 20, true)
    view.setUint16(6, 10, true)
    view.setUint16(8, flags, true)
    view.setUint16(28, nameBytes.length, true)
    view.setUint32(42, offset, true)
    central.set(nameBytes, 46)
    locals.push(local)
    centrals.push(central)
    offset += local.length
  }
  const directorySize = centrals.reduce((sum, part) => sum + part.length, 0)
  const commentBytes = encoder.encode(options.comment ?? '')
  const end = new Uint8Array(22 + commentBytes.length)
  const endView = new DataView(end.buffer)
  endView.setUint32(0, 0x06054b50, true)
  endView.setUint16(8, names.length, true)
  endView.setUint16(10, names.length, true)
  endView.setUint32(12, directorySize, true)
  endView.setUint32(16, offset, true)
  endView.setUint16(20, commentBytes.length, true)
  end.set(commentBytes, 22)
  return new Blob([...locals, ...centrals, end] as BlobPart[])
}

function bytesOf(blob: Blob): Promise<Uint8Array> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(new Uint8Array(reader.result as ArrayBuffer))
    reader.onerror = () => reject(reader.error)
    reader.readAsArrayBuffer(blob)
  })
}

async function patched(blob: Blob, edit: (bytes: Uint8Array, view: DataView) => void): Promise<Blob> {
  const bytes = await bytesOf(blob)
  edit(bytes, new DataView(bytes.buffer))
  return new Blob([bytes as BlobPart])
}

describe('readZipNames', () => {
  it('reads the names of a zip', async () => {
    expect(await readZipNames(storedZip(['wocai-export.json', 'demo/a.py']))).toEqual(['wocai-export.json', 'demo/a.py'])
  })

  it('reads the names of a zip that has a comment', async () => {
    expect(await readZipNames(storedZip(['wocai-export.json', 'demo/a.py'], { comment: 'made by a friend' }))).toEqual([
      'wocai-export.json',
      'demo/a.py',
    ])
  })

  it('decodes UTF-8 names when the flag is set', async () => {
    expect(await readZipNames(storedZip(['demo/é.py'], { utf8: true }))).toEqual(['demo/é.py'])
  })

  it('decodes names as ASCII when the flag is not set', async () => {
    const names = await readZipNames(storedZip(['demo/é.py']))
    expect(names).toHaveLength(1)
    expect(names?.[0].endsWith('.py')).toBe(true)
  })

  it('gives null for a file that is not a zip', async () => {
    expect(await readZipNames(new Blob(['hello, this is not a zip file at all']))).toBeNull()
    expect(await readZipNames(new Blob([]))).toBeNull()
  })

  it('gives null for more than 10,000 entries', async () => {
    const blob = await patched(storedZip(['a', 'b']), (bytes, view) => {
      const end = bytes.length - 22
      view.setUint16(end + 8, 10_001, true)
      view.setUint16(end + 10, 10_001, true)
    })
    expect(await readZipNames(blob)).toBeNull()
  })

  it('gives null for a directory over 8 MiB', async () => {
    const blob = await patched(storedZip(['a']), (bytes, view) => {
      view.setUint32(bytes.length - 22 + 12, 8_388_609, true)
    })
    expect(await readZipNames(blob)).toBeNull()
  })

  it('gives null for a directory outside the file', async () => {
    const blob = await patched(storedZip(['a']), (bytes, view) => {
      view.setUint32(bytes.length - 22 + 16, 5_000_000, true)
    })
    expect(await readZipNames(blob)).toBeNull()
  })

  it('gives null for a truncated entry', async () => {
    const blob = await patched(storedZip(['a', 'b']), (bytes, view) => {
      // The first entry claims a name longer than the directory.
      const first = bytes.length - 22 - (46 + 1) * 2
      view.setUint16(first + 28, 60_000, true)
    })
    expect(await readZipNames(blob)).toBeNull()
  })

  it('gives null for a zip64 locator that points nowhere', async () => {
    const zip = storedZip(['a'])
    const bytes = await bytesOf(zip)
    const locator = new Uint8Array(20)
    const view = new DataView(locator.buffer)
    view.setUint32(0, 0x07064b50, true)
    view.setBigUint64(8, 999_999n, true)
    const at = bytes.length - 22
    const joined = new Uint8Array(bytes.length + 20)
    joined.set(bytes.subarray(0, at))
    joined.set(locator, at)
    joined.set(bytes.subarray(at), at + 20)
    expect(await readZipNames(new Blob([joined as BlobPart]))).toBeNull()
  })

  it('gives null for a spanned archive', async () => {
    const blob = await patched(storedZip(['a']), (bytes, view) => {
      view.setUint16(bytes.length - 22 + 4, 1, true)
    })
    expect(await readZipNames(blob)).toBeNull()
  })

  it('does not throw for any short input', async () => {
    for (const size of [1, 3, 21, 22, 23]) {
      expect(await readZipNames(new Blob([new Uint8Array(size)]))).toBeNull()
    }
  })
})

describe('countScripts', () => {
  it('counts the .py files under the root folder only', () => {
    expect(
      countScripts(['wocai-export.json', 'demo/agents/x/workflow/10-a/scripts/run.PY', 'demo/files/a.txt', 'demo/x/']),
    ).toBe(1)
  })

  it('does not count the manifest or a folder named like a script', () => {
    expect(countScripts(['tool.py', 'demo/odd.py/'])).toBe(0)
  })
})

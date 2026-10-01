import { describe, expect, it } from 'vitest'

import type { HistoryEntryView } from '../api/historyTypes'
import { formatBytes, formatWhen, writerOf } from './meta'

function entry(overrides: Partial<HistoryEntryView>): HistoryEntryView {
  return {
    at: '2026-10-01T09:00:00Z',
    author: { id: 'local', kind: 'user' },
    canvas: [],
    command: 'WriteFile',
    during_runs: [],
    failed: null,
    files: [],
    id: 'e1',
    paths: [],
    reason: null,
    reversible: true,
    seq: 1,
    skipped: [],
    state: 'live',
    summary: 'wrote a file',
    undo_of: [],
    ...overrides,
  }
}

describe('writerOf (R22)', () => {
  it('names the author of the newest entry that touches the path', () => {
    const entries = [
      entry({ id: 'e2', author: { id: 't7', kind: 'assistant' }, paths: ['files/notes.md'], at: '2026-10-01T10:00:00Z' }),
      entry({ id: 'e1', paths: ['files/notes.md'] }),
    ]
    expect(writerOf('files/notes.md', entries)).toEqual({ who: 'The Assistant', at: '2026-10-01T10:00:00Z' })
  })

  it('finds a file that an entry moved to the path', () => {
    const moved = entry({ files: [{ op: 'move', path: 'files/a.md', to: 'files/b.md', captured: false }] })
    expect(writerOf('files/b.md', [moved]).who).toBe('You')
  })

  it('says "A run" for a file under runs/, and nothing without an entry', () => {
    expect(writerOf('agents/a/runs/r1/report.md', []).who).toBe('A run')
    expect(writerOf('files/x.md', [])).toEqual({ who: null, at: null })
  })
})

describe('formatBytes', () => {
  it('writes bytes, KB and MB', () => {
    expect(formatBytes(30)).toBe('30 bytes')
    expect(formatBytes(2048)).toBe('2.0 KB')
    expect(formatBytes(3 * 1024 * 1024)).toBe('3.0 MB')
  })
})

describe('formatWhen', () => {
  it('says Today and Yesterday, else the date', () => {
    const now = new Date(2026, 9, 1, 15, 0)
    expect(formatWhen(new Date(2026, 9, 1, 9, 5).toISOString(), now)).toMatch(/^Today /)
    expect(formatWhen(new Date(2026, 8, 30, 9, 5).toISOString(), now)).toMatch(/^Yesterday /)
    expect(formatWhen(new Date(2026, 8, 20, 9, 5).toISOString(), now)).not.toMatch(/^(Today|Yesterday)/)
  })
})

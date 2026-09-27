import { describe, expect, it } from 'vitest'

import { authorLabel, duringRunLabel, entryLabel } from './format'
import type { HistoryEntryView } from '../api/historyTypes'

describe('history format', () => {
  it('maps the four author kinds to their labels', () => {
    expect(authorLabel({ kind: 'user', id: 'local' })).toBe('You')
    expect(authorLabel({ kind: 'assistant', id: 't_1' })).toBe('Assistant · turn t_1')
    expect(authorLabel({ kind: 'agent_run', id: '20260916-100000' })).toBe('Run 20260916-100000')
    expect(authorLabel({ kind: 'agent_run', id: 'environment-install' })).toBe('Environment install')
    expect(authorLabel({ kind: 'disk_edit', id: 'watcher' })).toBe('Edited on disk')
  })
  it('names the startup scan as an edit made while the app was off', () => {
    expect(authorLabel({ kind: 'disk_edit', id: 'startup' })).toBe('Edited while the app was off')
  })
  const entry: HistoryEntryView = {
    id: 'h1', seq: 1, at: '2026-09-16T10:00:00Z', author: { kind: 'user', id: 'local' },
    command: 'WriteFile', summary: 'wrote agents/x/soul.md', paths: [], files: [], canvas: [],
    reversible: true, reason: null, undo_of: [], skipped: [], during_runs: [], failed: null, state: 'live',
  }
  it('composes summary and author into one label', () => {
    expect(entryLabel(entry)).toBe('wrote agents/x/soul.md (You)')
  })
  it('says which agent and run were live when a disk edit was recorded (BUG-028)', () => {
    const disk: HistoryEntryView = {
      ...entry,
      author: { kind: 'disk_edit', id: 'watcher' },
      during_runs: ['extractor/20260918-101010'],
    }
    expect(entryLabel(disk)).toBe(
      "wrote agents/x/soul.md (Edited on disk) — while extractor's run 20260918-101010 was running",
    )
  })
  it('names two agents when both were live', () => {
    const disk: HistoryEntryView = {
      ...entry,
      author: { kind: 'disk_edit', id: 'watcher' },
      during_runs: ['extractor/20260918-101010', 'classifier/20260918-101010'],
    }
    expect(entryLabel(disk)).toBe(
      "wrote agents/x/soul.md (Edited on disk) — while extractor's run 20260918-101010, " +
        "classifier's run 20260918-101010 was running",
    )
  })
  it('does not repeat the failure of a partial entry — the summary already carries it', () => {
    const partial: HistoryEntryView = {
      ...entry,
      summary: 'wrote agents/x/soul.md — failed after writing 1 change(s): PathError: the folder name is taken',
      failed: 'PathError: the folder name is taken',
    }
    expect(entryLabel(partial)).toBe(
      'wrote agents/x/soul.md — failed after writing 1 change(s): PathError: the folder name is taken (You)',
    )
  })
})

describe('duringRunLabel', () => {
  it('splits an agent-qualified id into "agent\'s run <id>" (BUG-028)', () => {
    expect(duringRunLabel('extractor/20260918-101010')).toBe("extractor's run 20260918-101010")
  })
  it('falls back to the bare id for a value with no agent (an older log, or a hand edit)', () => {
    expect(duringRunLabel('20260918-101010')).toBe('run 20260918-101010')
  })
})

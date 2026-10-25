import { describe, expect, it } from 'vitest'

import type { ProjectExportView } from '../api/types'
import { exportFactsLines, importedMessage, leftOutNote } from './transferText'

const view = (over: Partial<ProjectExportView> = {}): ProjectExportView => ({
  token: 't',
  file_name: 'demo.zip',
  expires_at: '2026-10-18T10:10:00Z',
  zip_bytes: 2048,
  content_bytes: 5 * 1024 * 1024,
  files: 12,
  left_out: 0,
  importable: true,
  warnings: [],
  ...over,
})

describe('transferText', () => {
  it('says how many names are left out', () => {
    expect(leftOutNote(0)).toBeNull()
    expect(leftOutNote(1)).toBe(
      '1 name is left out: a name that starts with a dot, a __pycache__ folder, a temp file, a link or a name the app cannot use.',
    )
    expect(leftOutNote(3)).toBe(
      '3 names are left out: names that start with a dot, __pycache__ folders, temp files, links and names the app cannot use.',
    )
  })

  it('gives the size, then the left-out note, then each warning', () => {
    expect(exportFactsLines(view())).toEqual(['Size: 2.0 KB (12 files, 5.0 MB before compression)'])
    expect(exportFactsLines(view({ files: 1 }))).toEqual(['Size: 2.0 KB (1 file, 5.0 MB before compression)'])
    expect(exportFactsLines(view({ left_out: 1, warnings: ['w1', 'w2'] }))).toEqual([
      'Size: 2.0 KB (12 files, 5.0 MB before compression)',
      leftOutNote(1),
      'w1',
      'w2',
    ])
  })

  it('names the new project and each agent model', () => {
    expect(
      importedMessage({
        id: 'demo-2',
        agents: [
          { agent: 'extractor', model: 'glm', configured: true },
          { agent: 'writer', model: 'gpt', configured: false },
          { agent: 'reviewer', model: null, configured: false },
        ],
      }),
    ).toBe(
      'Imported as "demo-2". extractor uses glm. writer: model "gpt" is not configured; choose a model in its settings. reviewer: no model is chosen.',
    )
  })

  it('names only the project when it has no agent', () => {
    expect(importedMessage({ id: 'demo', agents: [] })).toBe('Imported as "demo".')
  })
})

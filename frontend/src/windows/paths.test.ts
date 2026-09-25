import { describe, expect, it } from 'vitest'

import { isImagePath, isRunFile, splitPath } from './paths'

describe('isRunFile', () => {
  it('is true for a file anywhere inside a run folder', () => {
    expect(isRunFile('agents/a/runs/r1/report.md')).toBe(true)
    expect(isRunFile('agents/a/runs/r1/sub/nested.csv')).toBe(true)
  })

  it('is false for everything else', () => {
    expect(isRunFile('files/a.csv')).toBe(false)
    expect(isRunFile('agents/a/soul.md')).toBe(false)
    expect(isRunFile('agents/a/workflow/10-x/rules.md')).toBe(false)
    expect(isRunFile('agents/a/workspace/scratch.py')).toBe(false)
  })
})

describe('isImagePath', () => {
  it('recognizes the four raster extensions, case-insensitively', () => {
    for (const ext of ['png', 'JPG', 'jpeg', 'gif', 'WebP']) {
      expect(isImagePath(`agents/a/runs/r1/pic.${ext}`)).toBe(true)
    }
  })

  it('is false for a text file or an extensionless path', () => {
    expect(isImagePath('agents/a/soul.md')).toBe(false)
    expect(isImagePath('files/no-extension')).toBe(false)
  })
})

describe('splitPath', () => {
  it('splits a path into its folder and file name', () => {
    expect(splitPath('agents/a/workflow/10-x/rules.md')).toEqual({ folder: 'agents/a/workflow/10-x', name: 'rules.md' })
  })

  it('has an empty folder for a file at the project root', () => {
    expect(splitPath('canvas.json')).toEqual({ folder: '', name: 'canvas.json' })
  })
})

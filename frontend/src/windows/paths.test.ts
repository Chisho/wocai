import { describe, expect, it } from 'vitest'

import { isImagePath, isMarkdownPath, scriptAgent, splitPath } from './paths'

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

describe('scriptAgent', () => {
  it('names the agent of a .py file under agents/<a>/', () => {
    expect(scriptAgent('agents/a/workspace/tool.py')).toBe('a')
    expect(scriptAgent('agents/a/workflow/10-x/scripts/s.py')).toBe('a')
  })

  it('is null for anything else', () => {
    expect(scriptAgent('files/tool.py')).toBeNull()
    expect(scriptAgent('agents/a/soul.md')).toBeNull()
    expect(scriptAgent('agents/tool.py')).toBeNull()
  })
})

describe('isMarkdownPath', () => {
  it('is true for .md in any case, false for other files', () => {
    expect(isMarkdownPath('agents/a/soul.md')).toBe(true)
    expect(isMarkdownPath('files/README.MD')).toBe(true)
    expect(isMarkdownPath('files/notes.mdx')).toBe(false)
    expect(isMarkdownPath('files/md')).toBe(false)
  })
})

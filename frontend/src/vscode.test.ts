import { describe, expect, it } from 'vitest'

import { vscodeUrl, type VscodeTarget } from './vscode'

const target: VscodeTarget = { containerName: 'wocai', projectsRoot: '/data/projects' }
const PREFIX = 'vscode://vscode-remote/attached-container+776f636169'

describe('vscodeUrl', () => {
  it('encodes the container name as lowercase UTF-8 hex', () => {
    expect(vscodeUrl({ ...target, containerName: 'wocai-probe' }, 'demo', '', 'folder')).toBe(
      'vscode://vscode-remote/attached-container+776f6361692d70726f6265/data/projects/demo',
    )
  })

  it('adds :1 to a file, so VS Code opens it as a file', () => {
    expect(vscodeUrl(target, 'demo', 'agents/extractor/soul.md', 'file')).toBe(
      `${PREFIX}/data/projects/demo/agents/extractor/soul.md:1`,
    )
  })

  it('adds nothing to a folder, so VS Code opens it as a folder', () => {
    expect(vscodeUrl(target, 'demo', 'agents/extractor', 'folder')).toBe(`${PREFIX}/data/projects/demo/agents/extractor`)
  })

  it('links the project root when there is no relpath', () => {
    expect(vscodeUrl(target, 'demo', '', 'folder')).toBe(`${PREFIX}/data/projects/demo`)
  })

  it('percent-encodes space, #, ? and % in a segment', () => {
    expect(vscodeUrl(target, 'demo', 'files/a b#1?x%2.csv', 'file')).toBe(
      `${PREFIX}/data/projects/demo/files/a%20b%231%3Fx%252.csv:1`,
    )
  })

  it('encodes a non-ASCII project name and file name', () => {
    expect(vscodeUrl(target, 'Café', 'files/naïve.md', 'file')).toBe(
      `${PREFIX}/data/projects/Caf%C3%A9/files/na%C3%AFve.md:1`,
    )
  })

  it('drops ., .. and empty segments from every part', () => {
    expect(vscodeUrl({ ...target, projectsRoot: '/data//projects/' }, 'demo', '../a/./b//c.md', 'file')).toBe(
      `${PREFIX}/data/projects/demo/a/b/c.md:1`,
    )
  })

  it('hex-encodes a non-ASCII container name as UTF-8 bytes', () => {
    expect(vscodeUrl({ ...target, containerName: 'é' }, 'demo', '', 'folder')).toBe(
      'vscode://vscode-remote/attached-container+c3a9/data/projects/demo',
    )
  })
})

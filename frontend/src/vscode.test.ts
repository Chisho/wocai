import { describe, expect, it } from 'vitest'

import { projectPath, vscodeFileLink } from './vscode'

describe('vscodeFileLink', () => {
  it('makes a vscode://file/ link with forward slashes, the drive kept and each segment encoded', () => {
    expect(vscodeFileLink('D:\\Ana Maria\\p\\x.md')).toBe('vscode://file/D:/Ana%20Maria/p/x.md')
  })

  it('takes forward slashes too, and a folder gets no suffix', () => {
    expect(vscodeFileLink('D:/Wocai/projects/demo/agents/extractor')).toBe(
      'vscode://file/D:/Wocai/projects/demo/agents/extractor',
    )
  })

  it('percent-encodes space, #, ? and % in a segment', () => {
    expect(vscodeFileLink('D:\\p\\files\\a b#1?x%2.csv')).toBe('vscode://file/D:/p/files/a%20b%231%3Fx%252.csv')
  })

  it('encodes a non-ASCII name as UTF-8', () => {
    expect(vscodeFileLink('D:\\Users\\Ana Maria\\Wocai\\raport ştiinţific.pdf')).toBe(
      'vscode://file/D:/Users/Ana%20Maria/Wocai/raport%20%C5%9Ftiin%C5%A3ific.pdf',
    )
  })

  it('keeps the two leading slashes of a UNC path, and encodes the server, the share and each segment', () => {
    expect(vscodeFileLink('\\\\server\\share\\Ana Maria\\x.md')).toBe('vscode://file//server/share/Ana%20Maria/x.md')
    expect(vscodeFileLink('\\\\file server\\my#share\\p')).toBe('vscode://file//file%20server/my%23share/p')
    expect(vscodeFileLink(projectPath('\\\\nas\\wocai\\projects', 'demo', 'files/a.csv'))).toBe(
      'vscode://file//nas/wocai/projects/demo/files/a.csv',
    )
  })

  it('drops ., .. and empty segments', () => {
    expect(vscodeFileLink('D:\\\\p\\.\\..\\a\\\\b.md')).toBe('vscode://file/D:/p/a/b.md')
  })
})

describe('projectPath', () => {
  it('joins the projects root, the project and the relative path', () => {
    expect(projectPath('D:\\Wocai\\projects', 'demo', 'agents/extractor/soul.md')).toBe(
      'D:\\Wocai\\projects/demo/agents/extractor/soul.md',
    )
  })

  it('names the project folder when there is no relative path', () => {
    expect(projectPath('D:\\Wocai\\projects', 'demo', '')).toBe('D:\\Wocai\\projects/demo')
  })

  it('gives a link that opens the file on this computer', () => {
    expect(vscodeFileLink(projectPath('D:\\Wocai\\projects', 'Café', 'files/naïve.md'))).toBe(
      'vscode://file/D:/Wocai/projects/Caf%C3%A9/files/na%C3%AFve.md',
    )
  })
})

import { describe, expect, it, vi } from 'vitest'

import { hasHostPath, hostPathProblem, openVscodeLink, vscodeFileUrl } from './vscode'

describe('vscodeFileUrl', () => {
  it('turns a Windows host path into a vscode://file URL with forward slashes', () => {
    expect(vscodeFileUrl('D:\\Wocai\\projects', 'demo', 'agents/extractor/soul.md')).toBe(
      'vscode://file/D:/Wocai/projects/demo/agents/extractor/soul.md',
    )
  })
  it('keeps a POSIX host path absolute', () => {
    expect(vscodeFileUrl('/home/u/wocai/projects', 'demo', 'files/in.csv')).toBe(
      'vscode://file/home/u/wocai/projects/demo/files/in.csv',
    )
  })
  it('points at the project folder when relpath is empty', () => {
    expect(vscodeFileUrl('D:\\Wocai\\projects\\', 'demo')).toBe('vscode://file/D:/Wocai/projects/demo')
  })
  it('percent-encodes each segment and keeps the slashes', () => {
    expect(vscodeFileUrl('/p', 'demo', 'files/a b#1.csv')).toBe('vscode://file/p/demo/files/a%20b%231.csv')
  })
  it('cannot be turned into another scheme by the setting', () => {
    const url = vscodeFileUrl('javascript:alert(1)//', 'demo', 'x')
    expect(url.startsWith('vscode://file/')).toBe(true)
  })
  it('drops . and .. segments from relpath', () => {
    expect(vscodeFileUrl('/p', 'demo', '../a/./b')).toBe('vscode://file/p/demo/a/b')
  })
  it('percent-encodes a # in the host path so it cannot start a fragment', () => {
    expect(vscodeFileUrl('/home/u#hack/projects', 'demo', 'x')).toBe(
      'vscode://file/home/u%23hack/projects/demo/x',
    )
  })
  it('keeps a drive-letter colon literal on the host path’s first segment only', () => {
    expect(vscodeFileUrl('D:\\Wocai\\projects', 'demo', 'x')).toBe('vscode://file/D:/Wocai/projects/demo/x')
  })
})

describe('hasHostPath', () => {
  it('is false for null', () => {
    expect(hasHostPath(null)).toBe(false)
  })
  it('is false for a whitespace-only value', () => {
    expect(hasHostPath('   ')).toBe(false)
  })
  it('is true for a real path', () => {
    expect(hasHostPath('D:\\Wocai\\projects')).toBe(true)
  })
})

describe('hostPathProblem', () => {
  it('refuses a blank value', () => {
    expect(hostPathProblem('')).toBe('Enter the host projects path.')
  })
  it('refuses a whitespace-only value', () => {
    expect(hostPathProblem('   ')).toBe('Enter the host projects path.')
  })
  it('refuses a relative path', () => {
    expect(hostPathProblem('Wocai/projects')).toMatch(/absolute/)
  })
  it('accepts a POSIX absolute path', () => {
    expect(hostPathProblem('/home/you/wocai/projects')).toBeNull()
  })
  it('accepts a Windows drive path with a backslash', () => {
    expect(hostPathProblem('D:\\Wocai\\projects')).toBeNull()
  })
  it('accepts a Windows drive path with a forward slash', () => {
    expect(hostPathProblem('D:/Wocai/projects')).toBeNull()
  })
  it('trims surrounding whitespace before judging it absolute', () => {
    expect(hostPathProblem('  /home/you/wocai/projects  ')).toBeNull()
  })
})

describe('openVscodeLink', () => {
  it('clicks an anchor that is in the document, then takes it out again', () => {
    const seen: { href: string; connected: boolean }[] = []
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      seen.push({ href: this.href, connected: this.isConnected })
    })
    openVscodeLink('vscode://file/home/you/wocai/projects/demo')
    expect(seen).toEqual([{ href: 'vscode://file/home/you/wocai/projects/demo', connected: true }])
    expect(document.querySelectorAll('a[href^="vscode://"]')).toHaveLength(0)
    click.mockRestore()
  })
})

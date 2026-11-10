import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { useAppStore } from '../store/appStore'
import { OpenInVsCode } from './OpenInVsCode'

const PREFIX = 'vscode://file/D:/Users/Ana%20Maria/Wocai/projects/demo'

describe('OpenInVsCode', () => {
  afterEach(() => {
    cleanup()
  })

  beforeEach(() => {
    useAppStore.setState({
      runtime: { projects_root: 'D:\\Users\\Ana Maria\\Wocai\\projects', sandbox: true, copilot_version: null },
    })
  })

  it('links a file on this computer', () => {
    render(<OpenInVsCode projectId="demo" relpath="agents/a/soul.md" label="VS Code" />)
    expect(screen.getByRole('link', { name: 'VS Code' }).getAttribute('href')).toBe(`${PREFIX}/agents/a/soul.md`)
  })

  it('links a folder, and the project folder when there is no relpath', () => {
    const { unmount } = render(<OpenInVsCode projectId="demo" relpath="agents/a" label="VS Code" />)
    expect(screen.getByRole('link', { name: 'VS Code' }).getAttribute('href')).toBe(`${PREFIX}/agents/a`)
    unmount()
    render(<OpenInVsCode projectId="demo" label="VS Code" />)
    expect(screen.getByRole('link', { name: 'VS Code' }).getAttribute('href')).toBe(PREFIX)
  })

  it('is disabled with a hint while the runtime is not loaded', () => {
    useAppStore.setState({ runtime: null })
    render(<OpenInVsCode projectId="demo" label="VS Code" />)
    expect(screen.queryByRole('link')).toBeNull()
    const label = screen.getByText('VS Code')
    expect(label.getAttribute('aria-disabled')).toBe('true')
    expect(label.getAttribute('title')).toBe('Open in VS Code is not ready: the app has not read where the projects are')
  })
})

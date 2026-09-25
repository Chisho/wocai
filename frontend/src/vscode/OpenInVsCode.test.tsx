import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { useAppStore } from '../store/appStore'
import { OpenInVsCode } from './OpenInVsCode'

const PREFIX = 'vscode://vscode-remote/attached-container+776f636169/data/projects/demo'

describe('OpenInVsCode', () => {
  afterEach(() => {
    cleanup()
  })

  beforeEach(() => {
    useAppStore.setState({ runtime: { container_name: 'wocai', projects_root: '/data/projects' } })
  })

  it('links a file into the container with :1', () => {
    render(<OpenInVsCode projectId="demo" relpath="agents/a/soul.md" kind="file" label="VS Code" />)
    expect(screen.getByRole('link', { name: 'VS Code' }).getAttribute('href')).toBe(`${PREFIX}/agents/a/soul.md:1`)
  })

  it('links a folder with no suffix', () => {
    render(<OpenInVsCode projectId="demo" relpath="agents/a" kind="folder" label="VS Code" />)
    expect(screen.getByRole('link', { name: 'VS Code' }).getAttribute('href')).toBe(`${PREFIX}/agents/a`)
  })

  it('is disabled with a hint when the app does not run in Docker', () => {
    useAppStore.setState({ runtime: { container_name: null, projects_root: '/data/projects' } })
    render(<OpenInVsCode projectId="demo" relpath="agents/a" kind="folder" label="VS Code" />)
    expect(screen.queryByRole('link')).toBeNull()
    const label = screen.getByText('VS Code')
    expect(label.getAttribute('aria-disabled')).toBe('true')
    expect(label.getAttribute('title')).toBe('Open in VS Code needs the app to run in Docker')
  })

  it('is disabled while the runtime is not loaded', () => {
    useAppStore.setState({ runtime: null })
    render(<OpenInVsCode projectId="demo" kind="folder" label="VS Code" />)
    expect(screen.queryByRole('link')).toBeNull()
  })
})

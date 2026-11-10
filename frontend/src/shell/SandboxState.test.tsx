import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { useAppStore } from '../store/appStore'
import { SandboxState } from './SandboxState'

const ROOT = 'C:\\Users\\Ana\\Wocai\\projects'

afterEach(() => {
  cleanup()
  useAppStore.setState({ runtime: null })
})

describe('SandboxState', () => {
  it('shows nothing until the runtime has loaded', () => {
    useAppStore.setState({ runtime: null })
    const { container } = render(<SandboxState />)
    expect(container.childElementCount).toBe(0)
    expect(screen.queryByText(/^Sandbox/)).toBeNull()
  })

  it('sandbox mode: "Sandbox on", not in the warning color, the Copilot version in the title', () => {
    useAppStore.setState({ runtime: { projects_root: ROOT, sandbox: true, copilot_version: '1.0.4' } })
    render(<SandboxState />)
    const state = screen.getByTestId('sandbox-state')
    expect(state.textContent).toBe('Sandbox on')
    expect(state.classList.contains('sandbox-state-off')).toBe(false)
    expect(state.title).toBe('Each stage and each Assistant turn runs in the sandbox of Copilot CLI. Copilot CLI 1.0.4.')
  })

  it('mode off: "Sandbox off" in the warning color; no version when the app observed none', () => {
    useAppStore.setState({ runtime: { projects_root: ROOT, sandbox: false, copilot_version: null } })
    render(<SandboxState />)
    const state = screen.getByTestId('sandbox-state')
    expect(state.textContent).toBe('Sandbox off')
    expect(state.classList.contains('sandbox-state-off')).toBe(true)
    expect(state.title).toBe('Copilot runs without its sandbox. This mode is for tests only.')
  })
})

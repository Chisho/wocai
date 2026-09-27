import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { NodeView } from '../api/types'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useShellStore } from '../store/shellStore'
import { useWindowStore } from '../store/windowStore'
import { AgentSettings } from './AgentSettings'
import { Inspector } from './Inspector'

const agent: NodeView = {
  id: 'agents/a',
  type: 'agent',
  path: 'agents/a',
  position: { x: 0, y: 0 },
  parent: null,
  label: 'a',
  status: 'ok',
  description: null,
  pin: null,
  resolved_path: null,
  template_error: null,
}

const settings = { model: null, budgets: { stage_token_budget: null, max_iterations: null }, outputs: [] }

function select(node: NodeView) {
  useCanvasStore.setState({ projectId: 'demo', nodes: [node], edges: [], selectedNodeId: node.id })
}

beforeEach(() => {
  useCanvasStore.getState().reset()
  useWindowStore.getState().reset()
  vi.restoreAllMocks()
})

afterEach(() => cleanup())

describe('Inspector', () => {
  it('names a broken agent.json in place of the settings, opens it, and loads the settings once it is fixed', async () => {
    const reason = 'agents/a/agent.json is not valid settings: Expecting value: line 1 column 1'
    const getSettings = vi.spyOn(api, 'getAgentSettings').mockResolvedValue(settings)
    vi.spyOn(api, 'listAgentRuns').mockResolvedValue({ runs: [] })
    select({ ...agent, template_error: reason })
    render(<Inspector projectId="demo" onOpenSettings={() => {}} />)

    const card = screen.getByRole('region', { name: 'Settings file error' })
    expect(card.textContent).toContain('cannot be read, so it has no Outputs')
    expect(card.textContent).toContain(reason)
    // No second failure beside it: the settings are not even asked for.
    expect(getSettings).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Open agent.json' }))
    expect(useWindowStore.getState().windows['agents/a/agent.json']).toBeDefined()

    // Fixed in VS Code: the next project view carries no template_error.
    act(() => select(agent))
    expect(await screen.findByTestId('agent-model-select')).toBeTruthy()
    expect(screen.queryByRole('region', { name: 'Settings file error' })).toBeNull()
  })

  it('shows no such card for a readable agent.json', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(settings)
    vi.spyOn(api, 'listAgentRuns').mockResolvedValue({ runs: [] })
    select(agent)
    render(<Inspector projectId="demo" onOpenSettings={() => {}} />)

    expect(await screen.findByTestId('agent-model-select')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Open agent.json' })).toBeNull()
  })

  it('AgentSettings loads again when the template_error of its agent changes', async () => {
    const getSettings = vi
      .spyOn(api, 'getAgentSettings')
      .mockRejectedValueOnce(new Error('agent.json is not valid settings'))
      .mockResolvedValue(settings)
    vi.spyOn(api, 'listAgentRuns').mockResolvedValue({ runs: [] })
    useCanvasStore.setState({ projectId: 'demo', nodes: [agent], edges: [] })
    const broken = { ...agent, template_error: 'agents/a/agent.json is not valid settings' }
    const { rerender } = render(<AgentSettings projectId="demo" agent={broken} onOpenSettings={() => {}} />)
    expect(await screen.findByText("Couldn't load this agent's settings.")).toBeTruthy()

    rerender(<AgentSettings projectId="demo" agent={agent} onOpenSettings={() => {}} />)
    expect(await screen.findByTestId('agent-model-select')).toBeTruthy()
    expect(getSettings).toHaveBeenCalledTimes(2)
  })

  it('a run start refused because the environment is not ready opens the Environment panel', async () => {
    const openPanel = vi.fn()
    useShellStore.setState({ opener: openPanel })
    useAppStore.setState({
      models: [{ label: 'm', base_url: 'http://x', model: 'm', key_set: true, key_file: null, temperature: 0.2, max_tokens: 100 }],
    })
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ ...settings, model: 'm' })
    vi.spyOn(api, 'listAgentRuns').mockResolvedValue({ runs: [] })
    vi.spyOn(api, 'startRun').mockRejectedValue(
      new ApiError(409, 'environment_not_ready', 'Installing the environment failed.'),
    )
    select(agent)
    render(<Inspector projectId="demo" onOpenSettings={() => {}} />)
    fireEvent.click(await screen.findByTestId('run-button'))
    await act(async () => {})
    expect(openPanel).toHaveBeenCalledWith('environment')
  })
})

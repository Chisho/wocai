import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { RunView } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useRunStore } from '../store/runStore'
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
  resolved_path: null,
  stale: null,
  template_error: null,
}

const settings = {
  model: null,
  budgets: { stage_token_budget: null, max_iterations: null },
  outputs: [],
  append_output: null,
}

function select(node: NodeView) {
  useCanvasStore.setState({ projectId: 'demo', nodes: [node], edges: [], selectedNodeId: node.id })
}

beforeEach(() => {
  useCanvasStore.getState().reset()
  useWindowStore.getState().reset()
  useRunStore.getState().resetRuns()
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

  it('an Output with no file shows the placeholder text, with no pin control', () => {
    vi.spyOn(api, 'listAgentRuns').mockResolvedValue({ runs: [] })
    select({
      ...agent,
      id: 'out:agents/a:report.md',
      type: 'output',
      path: 'agents/a/agent.json',
      parent: 'agents/a',
      label: 'report.md',
      status: 'placeholder',
    })
    render(<Inspector projectId="demo" onOpenSettings={() => {}} />)

    expect(
      screen.getByText(
        'Not produced yet. This Output shows the file of the newest successful agent run, or of a newer successful stage run that made it. That run has no file of this name.',
      ),
    ).toBeTruthy()
    expect(screen.queryByText(/pin/i)).toBeNull()
  })

  it('a stage shows its stage-run pane', async () => {
    const getPlan = vi.spyOn(api, 'getStageRunPlan').mockResolvedValue({
      stage: '10-x', position: 1, total: 1, source: null, stages: [], files: 0, bytes: 0, warnings: [], refusal: null,
    })
    select({ ...agent, id: 'agents/a/workflow/10-x', type: 'stage', path: 'agents/a/workflow/10-x', parent: 'agents/a', label: '10-x' })
    render(<Inspector projectId="demo" onOpenSettings={() => {}} />)

    expect(await screen.findByText('First stage: uses only the wired inputs')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Run this stage' })).toBeTruthy()
    expect(getPlan).toHaveBeenCalledWith('demo', 'a', '10-x')
  })

  it('a stage run in the run list has its stage badge, its source line and Resume, and a live one blocks Run', async () => {
    useAppStore.setState({
      models: [{ label: 'm', base_url: 'http://x', model: 'm', key_set: true, key_file: null, temperature: 0.2, max_tokens: 100, context_window: null, prices: null, send_reasoning: false, reasoning_effort: null }],
    })
    const record = { stage: '20-y', position: 2, total: 2, source: 'r0', copied: [], copy_done: true, copied_files: 1, copied_bytes: 5, warnings: [] }
    const failed: RunView = {
      project: 'demo', agent: 'a', agent_path: 'agents/a', kind: 'stage', status: 'failed',
      created_at: '2026-09-27T10:00:00Z', finished_at: '2026-09-27T10:00:05Z', resumed_at: null,
      model: { label: 'm', name: 'm' }, inputs: [], upstream: [], stages: [],
      usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 }, usage_known: true, cache_reported: false, masking_settings: null, masking_trigger_tokens: null, compaction_settings: null, compaction_trigger_tokens: null, reason: null,
      budget: null, script_limits: null, script: null, stage_run: record, run_id: 'stage-failed',
    }
    const live: RunView = { ...failed, status: 'running', finished_at: null, run_id: 'stage-live', created_at: '2026-09-27T11:00:00Z', stage_run: { ...record, source: null } }
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ ...settings, model: 'm' })
    vi.spyOn(api, 'listAgentRuns').mockResolvedValue({ runs: [failed, live] })
    select(agent)
    render(<Inspector projectId="demo" onOpenSettings={() => {}} />)

    const runButton = (await screen.findByTestId('run-button')) as HTMLButtonElement
    expect(runButton.disabled).toBe(true)
    expect(screen.getByText('A run is in progress: 20-y · stage run')).toBeTruthy()
    const [liveRow, failedRow] = screen.getAllByText(/^stage-(failed|live)$/).map((code) => code.closest('li')!)
    expect(failedRow.querySelector('.run-kind-badge')?.textContent).toBe('stage 20-y')
    expect(failedRow.textContent).toContain('Source: run r0')
    expect(within(failedRow).getByRole('button', { name: 'Resume' })).toBeTruthy()
    expect(liveRow.textContent).toContain('No earlier stage')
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
      models: [{ label: 'm', base_url: 'http://x', model: 'm', key_set: true, key_file: null, temperature: 0.2, max_tokens: 100, context_window: null, prices: null, send_reasoning: false, reasoning_effort: null }],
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

  it('lists script runs too, with a script badge, Delete and no Resume; a live one does not block Run', async () => {
    useAppStore.setState({
      models: [{ label: 'm', base_url: 'http://x', model: 'm', key_set: true, key_file: null, temperature: 0.2, max_tokens: 100, context_window: null, prices: null, send_reasoning: false, reasoning_effort: null }],
    })
    const base: RunView = {
      project: 'demo', agent: 'a', agent_path: 'agents/a', kind: 'agent', status: 'failed',
      created_at: '2026-09-27T10:00:00Z', finished_at: '2026-09-27T10:00:05Z', resumed_at: null,
      model: { label: 'm', name: 'm' }, inputs: [], upstream: [], stages: [],
      usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 }, usage_known: true, cache_reported: false, masking_settings: null, masking_trigger_tokens: null, compaction_settings: null, compaction_trigger_tokens: null, reason: null,
      budget: null, script_limits: null, script: null, stage_run: null, run_id: 'agent-run',
    }
    const script = {
      path: 'agents/a/workspace/tool.py', args: [], exit_code: 1, ended: 'exit' as const,
      duration_s: 0.5, made: [], made_truncated: false, made_hidden: 0,
    }
    const failedScript: RunView = { ...base, kind: 'script', run_id: 'script-failed', created_at: '2026-09-27T11:00:00Z', script }
    const liveScript: RunView = {
      ...base, kind: 'script', status: 'running', run_id: 'script-live', created_at: '2026-09-27T12:00:00Z',
      finished_at: null, script: { ...script, exit_code: null, ended: null, duration_s: null },
    }
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ ...settings, model: 'm' })
    vi.spyOn(api, 'listAgentRuns').mockResolvedValue({ runs: [base, failedScript, liveScript] })
    select(agent)
    render(<Inspector projectId="demo" onOpenSettings={() => {}} />)

    const runButton = (await screen.findByTestId('run-button')) as HTMLButtonElement
    expect(runButton.disabled).toBe(false)
    const rows = screen.getAllByText(/^(agent-run|script-failed|script-live)$/).map((code) => code.closest('li')!)
    expect(rows).toHaveLength(3)
    const [live, failed, agentRow] = rows
    expect(live.querySelector('.run-kind-badge')?.textContent).toBe('script')
    expect(failed.querySelector('.run-kind-badge')?.textContent).toBe('script')
    expect(failed.textContent).toContain('exit code 1')
    expect(within(failed).queryByRole('button', { name: 'Resume' })).toBeNull()
    expect(within(failed).getByRole('button', { name: 'Delete' })).toBeTruthy()
    expect(within(agentRow).getByRole('button', { name: 'Resume' })).toBeTruthy()
    expect(agentRow.querySelector('.run-kind-badge')).toBeNull()
  })
})


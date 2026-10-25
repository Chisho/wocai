import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ReactFlowProvider, type NodeProps } from 'reactflow'

import { api } from '../../api/client'
import type { RunView, StageState } from '../../api/runTypes'
import type { NodeView } from '../../api/types'
import { useCanvasStore } from '../../store/canvasStore'
import { useRunStore } from '../../store/runStore'
import { useToastStore } from '../../store/toastStore'
import { AgentNode, type AgentNodeData } from './AgentNode'

const node = (overrides: Partial<NodeView>): NodeView => ({
  id: 'x',
  type: 'stage',
  path: 'agents/a/workflow/10-x',
  position: null,
  parent: 'agents/a',
  label: '10-x',
  status: 'ok',
  description: null,
  resolved_path: null,
  stale: null,
  template_error: null,
  ...overrides,
})

const agent = node({ id: 'agents/a', type: 'agent', path: 'agents/a', label: 'a', parent: null })

const stages = [
  node({ id: 'agents/a/workflow/10-x', path: 'agents/a/workflow/10-x', label: '10-x' }),
  node({
    id: 'agents/a/workflow/20-y',
    path: 'agents/a/workflow/20-y',
    label: '20-y',
    status: 'missing',
  }),
]

const outputs = [
  node({
    id: 'out:agents/a:report.md',
    type: 'output',
    label: 'report.md',
    status: 'ok',
    resolved_path: 'agents/a/runs/r1/report.md',
  }),
  node({ id: 'out:agents/a:draft.md', type: 'output', label: 'draft.md', status: 'placeholder' }),
]

const stageState = (folder: string, status: StageState['status'], outputs: string[] = []): StageState => ({
  folder,
  status,
  attempts: status === 'pending' ? 0 : 1,
  started_at: null,
  finished_at: null,
  iterations: 0,
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  attempt_cache_reported: false,
  masking: [],
  compactions: [],
  attempt_iterations: 0,
  attempt_usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  outputs,
  reason: null,
  ended_by: status === 'finished' ? 'finish_stage' : null,
})

const run: RunView = {
  project: 'demo',
  agent: 'a',
  agent_path: 'agents/a',
  kind: 'agent',
  run_id: 'r1',
  status: 'running',
  created_at: '2026-09-02T10:00:00Z',
  finished_at: null,
  resumed_at: null,
  model: { label: 'glm', name: 'GLM' },
  inputs: [],
  upstream: [],
  stages: [
    stageState('10-x', 'finished', ['agents/a/runs/r1/report.md']),
    stageState('20-y', 'running'),
  ],
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 },
  usage_known: true,
  cache_reported: false,
  masking_settings: null, masking_trigger_tokens: null, compaction_settings: null, compaction_trigger_tokens: null,
  reason: null,
  budget: null,
  script_limits: null,
  script: null, stage_run: null,
}

function baseProps(data: AgentNodeData): NodeProps<AgentNodeData> {
  return {
    id: data.node.id,
    data,
    dragHandle: undefined,
    type: 'agent',
    selected: false,
    isConnectable: true,
    xPos: 0,
    yPos: 0,
    zIndex: 0,
    dragging: false,
  } as unknown as NodeProps<AgentNodeData>
}

function renderNode(data: AgentNodeData) {
  return render(
    <ReactFlowProvider>
      <AgentNode {...baseProps(data)} />
    </ReactFlowProvider>,
  )
}

const noModel = {
  model: null,
  budgets: { stage_token_budget: null, max_iterations: null },
  outputs: [],
  append_output: null,
}

beforeEach(() => {
  useCanvasStore.getState().reset()
  useCanvasStore.setState({ projectId: 'demo' })
  useRunStore.getState().resetRuns()
  useToastStore.getState().reset()
  vi.restoreAllMocks()
})

afterEach(() => cleanup())

describe('AgentNode', () => {
  it('renders stage rows in folder order, with a missing one flagged', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
    renderNode({ node: agent, stages, outputs: [] })

    expect(await screen.findByTestId(`node-${stages[0].id}`)).toBeTruthy()
    const names = screen.getAllByText(/^\d\d-[a-z]$/).map((el) => el.textContent)
    expect(names).toEqual(['10-x', '20-y'])
    expect(screen.getByTestId(`node-${stages[1].id}`).className).toContain('wocai-node-missing')
    expect(screen.getByTestId(`node-${stages[0].id}`).className).not.toContain('wocai-node-missing')
  })

  it('renders docked outputs with their ok / placeholder status', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
    renderNode({ node: agent, stages: [], outputs })

    expect(await screen.findByTestId(`node-${outputs[0].id}`)).toBeTruthy()
    expect(screen.getByTestId(`node-${outputs[0].id}`).className).not.toMatch(/missing|placeholder/)
    expect(screen.getByTestId(`node-${outputs[1].id}`).className).toContain('wocai-node-placeholder')
    expect(screen.getByText('not produced yet')).toBeTruthy()
  })

  it('renders an Output row with "run r1" and no pin mark', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
    renderNode({ node: agent, stages: [], outputs })

    const row = await screen.findByTestId(`node-${outputs[0].id}`)
    const hint = screen.getByText('run r1')
    expect(row.contains(hint)).toBe(true)
    expect(hint.getAttribute('title')).toBe('The newest successful run that made this file')
    expect(row.textContent).not.toContain('📌')
  })

  it("shows the agent's configured model once its settings load", async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ ...noModel, model: 'glm' })
    renderNode({ node: agent, stages: [], outputs: [] })

    expect(await screen.findByText('glm')).toBeTruthy()
  })

  it("lists a stage's declared outputs from the latest run and promotes one with name and description only", async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
    const updateSpy = vi.spyOn(api, 'updateAgentSettings').mockResolvedValue({
      project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 },
      edge_id: null, renamed: {},
      node_id: null,
    })
    useRunStore.getState().upsertRun(run)
    renderNode({ node: agent, stages, outputs: [] })

    expect(await screen.findByText('report.md')).toBeTruthy()
    // The still-running stage declared nothing yet.
    expect(screen.queryByText('20-y')).toBeTruthy()

    fireEvent.click(screen.getByText('+ template'))
    expect(updateSpy).toHaveBeenCalledWith('demo', 'a', {
      append_output: { name: 'report.md', description: '' },
    })
  })

  it('disables "promote" for a stage output already in the template', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
    useRunStore.getState().upsertRun(run)
    renderNode({ node: agent, stages, outputs: [outputs[0]] })

    expect(await screen.findByText('in template')).toBeTruthy()
    const button = screen.getByText('in template').closest('button')
    expect(button?.disabled).toBe(true)
  })

  it('shows a broken agent.json in words where the Outputs would be, and blocks promote', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
    const updateSpy = vi.spyOn(api, 'updateAgentSettings')
    useRunStore.getState().upsertRun(run)
    const message = 'agents/a/agent.json is not valid settings: outputs.0.name: field required'
    renderNode({ node: { ...agent, template_error: message }, stages, outputs: [] })

    expect(await screen.findByText('Outputs unavailable')).toBeTruthy()
    expect(screen.getByText(message)).toBeTruthy()
    const promote = screen.getByText('+ template').closest('button')
    expect(promote?.disabled).toBe(true)
    expect(promote?.title).toMatch(/Fix agent.json first/)
    fireEvent.click(promote!)
    expect(updateSpy).not.toHaveBeenCalled()
  })

  it('sends one promote at a time: the button is disabled until the answer lands', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
    let answer!: (value: Awaited<ReturnType<typeof api.updateAgentSettings>>) => void
    const updateSpy = vi
      .spyOn(api, 'updateAgentSettings')
      .mockReturnValue(new Promise((resolve) => (answer = resolve)))
    useRunStore.getState().upsertRun(run)
    renderNode({ node: agent, stages, outputs: [] })

    const promote = (await screen.findByText('+ template')).closest('button')!
    fireEvent.click(promote)
    fireEvent.click(promote)
    expect(updateSpy).toHaveBeenCalledTimes(1)
    expect(promote.disabled).toBe(true)

    await act(async () =>
      answer({ project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 }, edge_id: null, node_id: null, renamed: {} }),
    )
    expect(promote.disabled).toBe(false)
  })
})

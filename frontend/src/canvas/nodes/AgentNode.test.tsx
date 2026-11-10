import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ReactFlowProvider, type NodeProps } from 'reactflow'

import { ApiError, api } from '../../api/client'
import type { RunView, StageState, StaleNote } from '../../api/runTypes'
import type { NodeView } from '../../api/types'
import { useCanvasStore } from '../../store/canvasStore'
import { useRunStore } from '../../store/runStore'
import { useToastStore } from '../../store/toastStore'
import { useWindowStore } from '../../store/windowStore'
import { staleSentence } from '../stale'
import { AgentNode, type AgentNodeData } from './AgentNode'

const updateNodeInternals = vi.hoisted(() => vi.fn())

vi.mock('reactflow', async (importOriginal) => ({
  ...(await importOriginal<typeof import('reactflow')>()),
  useUpdateNodeInternals: () => updateNodeInternals,
}))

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
  stage_folders: [],
  stages_not_on_canvas: [],
  stages_error: null,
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
  time_limit_s: null,
  session_file: null,
  sandbox: null,
  copilot_version: null,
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
  model: 'glm',
  inputs: [],
  upstream: [],
  stages: [
    stageState('10-x', 'finished', ['agents/a/runs/r1/report.md']),
    stageState('20-y', 'running'),
  ],
  reason: null,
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
  time_limit_minutes: null,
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

  it("shows the agent's Copilot model once its settings load, and 'default model' for none", async () => {
    const settings = vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ ...noModel, model: 'glm' })
    const { unmount } = renderNode({ node: agent, stages: [], outputs: [] })
    expect(await screen.findByText('glm')).toBeTruthy()
    unmount()
    settings.mockResolvedValue(noModel)
    renderNode({ node: agent, stages: [], outputs: [] })
    expect(await screen.findByText('default model')).toBeTruthy()
  })

  it("lists a stage's declared outputs from the latest run and promotes one with name and description only", async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
    const updateSpy = vi.spyOn(api, 'updateAgentSettings').mockResolvedValue({
      project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, agents_not_on_canvas: [], agents_not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 },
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
      answer({ project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, agents_not_on_canvas: [], agents_not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 }, edge_id: null, node_id: null, renamed: {} }),
    )
    expect(promote.disabled).toBe(false)
  })

  it('shows a Run icon first on each stage row and starts a stage run', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ ...noModel, model: 'glm' })
    const started: RunView = {
      ...run,
      run_id: 't1',
      kind: 'stage',
      stages: [stageState('10-x', 'running')],
      stage_run: { stage: '10-x', position: 1, total: 2, source: null, copied: [], copy_done: true, copied_files: 0, copied_bytes: 0, warnings: [] },
    }
    const start = vi.spyOn(api, 'startStageRun').mockResolvedValue(started)
    renderNode({ node: agent, stages: [stages[0], { ...stages[1], status: 'ok' }], outputs: [] })
    await screen.findByText('glm')

    for (const stage of ['10-x', '20-y']) {
      const row = screen.getByTestId(`node-agents/a/workflow/${stage}`)
      const icon = screen.getByRole('button', { name: `Run stage ${stage} alone` })
      expect(row.querySelector('.wf-row-actions')?.firstElementChild).toBe(icon)
      expect(icon.getAttribute('title')).toBe(
        'Run this stage alone, from the results of the newest run that has the earlier stages',
      )
      expect((icon as HTMLButtonElement).disabled).toBe(false)
    }
    fireEvent.click(screen.getByRole('button', { name: 'Run stage 10-x alone' }))
    expect(start).toHaveBeenCalledWith('demo', 'a', '10-x')
    await act(async () => {})
    expect(useRunStore.getState().runs.t1?.kind).toBe('stage')
  })

  it('disables the Run icon with the reason when a workflow run is live; an agent with no model can run', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
    // A live stage run of the agent blocks it; a live script run does not.
    useRunStore.getState().upsertRun({ ...run, run_id: 's1', kind: 'script', stages: [] })
    renderNode({ node: agent, stages: [stages[0]], outputs: [] })
    await screen.findByText('default model')
    const icon = screen.getByRole('button', { name: 'Run stage 10-x alone' }) as HTMLButtonElement
    expect(icon.disabled).toBe(false)
    act(() =>
      useRunStore.getState().upsertRun({
        ...run,
        run_id: 't1',
        kind: 'stage',
        stages: [stageState('10-x', 'running')],
        stage_run: { stage: '10-x', position: 1, total: 1, source: null, copied: [], copy_done: true, copied_files: 0, copied_bytes: 0, warnings: [] },
      }),
    )
    expect(icon.disabled).toBe(true)
    expect(icon.title).toBe('A run of this agent is in progress.')
    // The running stage of the stage run glows.
    expect(screen.getByTestId('node-agents/a/workflow/10-x').className).toContain('wf-stage-row-running')

    // A live agent run blocks it too.
    act(() => {
      useRunStore.getState().replaceRuns([{ ...run, run_id: 'r2', kind: 'agent', status: 'pending' }])
    })
    expect(icon.disabled).toBe(true)
    expect(icon.title).toBe('A run of this agent is in progress.')
    act(() => {
      useRunStore.getState().replaceRuns([{ ...run, run_id: 'r2', kind: 'agent', status: 'finished' }])
    })
    expect(icon.disabled).toBe(false)
  })

  it('sends one stage-run start at a time: a second press while the first is pending does nothing', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ ...noModel, model: 'glm' })
    let answer!: (value: RunView) => void
    const start = vi
      .spyOn(api, 'startStageRun')
      .mockReturnValue(new Promise<RunView>((resolve) => (answer = resolve)))
    renderNode({ node: agent, stages: [stages[0]], outputs: [] })
    await screen.findByText('glm')

    const icon = screen.getByRole('button', { name: 'Run stage 10-x alone' })
    fireEvent.click(icon)
    fireEvent.click(icon)
    expect(start).toHaveBeenCalledTimes(1)
    expect(useToastStore.getState().toasts).toEqual([])

    await act(async () => answer({ ...run, run_id: 't1', kind: 'stage', status: 'finished', stages: [stageState('10-x', 'finished')] }))
    fireEvent.click(icon)
    expect(start).toHaveBeenCalledTimes(2)
  })

  it('sends a start again after a refusal: the busy guard resets', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ ...noModel, model: 'glm' })
    const start = vi
      .spyOn(api, 'startStageRun')
      .mockRejectedValueOnce(new ApiError(409, 'run_in_progress', 'Agent a already has a run in progress'))
      .mockResolvedValueOnce({ ...run, run_id: 't1', kind: 'stage', stages: [stageState('10-x', 'running')] })
    renderNode({ node: agent, stages: [stages[0]], outputs: [] })
    await screen.findByText('glm')

    const icon = screen.getByRole('button', { name: 'Run stage 10-x alone' })
    fireEvent.click(icon)
    await act(async () => {})
    expect(start).toHaveBeenCalledTimes(1)
    expect(useToastStore.getState().toasts).toHaveLength(1)

    fireEvent.click(icon)
    await act(async () => {})
    expect(start).toHaveBeenCalledTimes(2)
    expect(useRunStore.getState().runs.t1?.kind).toBe('stage')
  })

  it('shows the server refusal as a toast', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ ...noModel, model: 'glm' })
    const message =
      'Stage 20-y needs the results of 10-x. No run has finished 10-x. Run the agent, or run stage 10-x first.'
    vi.spyOn(api, 'startStageRun').mockRejectedValue(new ApiError(409, 'upstream_not_produced', message))
    renderNode({ node: agent, stages: [stages[0], { ...stages[1], status: 'ok' }], outputs: [] })
    await screen.findByText('glm')
    fireEvent.click(screen.getByRole('button', { name: 'Run stage 20-y alone' }))
    await act(async () => {})
    expect(useToastStore.getState().toasts.map((toast) => toast.message)).toEqual([message])
  })

  it('shows the stale badge with its sentence and no missing state on an Output row', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
    const note: StaleNote = {
      run: 'r1',
      made_by: '20-y',
      stage: '10-x',
      based_on: '2026-09-02T10:00:00Z',
      stage_run: 't1',
      since: '2026-09-03T10:00:00Z',
    }
    renderNode({ node: agent, stages: [], outputs: [{ ...outputs[0], stale: note }, outputs[1]] })

    const row = await screen.findByTestId(`node-${outputs[0].id}`)
    const badge = within(row).getByText('stale')
    expect(badge.className).toContain('wocai-node-stale')
    expect(badge.getAttribute('title')).toBe(staleSentence(note))
    expect(row.className).not.toContain('wocai-node-missing')
    expect(within(row).queryByText('file missing')).toBeNull()
    expect(within(row).getByText('run r1')).toBeTruthy()
    // An Output that is not stale has no badge.
    expect(within(screen.getByTestId(`node-${outputs[1].id}`)).queryByText('stale')).toBeNull()
  })
})

describe('AgentNode stage folders with no node', () => {
  const mutation = {
    project: {
      id: 'demo',
      canvas: { nodes: [], edges: [] },
      not_on_canvas: [],
      not_on_canvas_hidden: 0,
      agents_not_on_canvas: [],
      agents_not_on_canvas_hidden: 0,
      not_declared: [],
      not_declared_hidden: 0,
    },
    edge_id: null,
    node_id: null,
    renamed: {},
  }
  const CONFIRM = 'Undo restores it, except a file above the history limit.'
  const okStages = [stages[0], { ...stages[1], status: 'ok' as const }]
  const withFolders = (...folders: string[]) => ({ ...agent, stages_not_on_canvas: folders })
  const button = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement

  beforeEach(() => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
  })

  it('shows a row with the folder name and the mark, merged in number order', async () => {
    renderNode({ node: withFolders('05-a', '15-b'), stages: okStages, outputs: [] })

    const row = await screen.findByTestId('stage-folder-15-b')
    expect(within(row).getByText('15-b')).toBeTruthy()
    expect(within(row).getByText('Not on canvas')).toBeTruthy()
    expect(row.className).toContain('nodrag')
    expect(row.className).toContain('nokey')
    expect(row.querySelector('.wf-row-actions')).toBeTruthy()
    expect(row.querySelector('.react-flow__handle')).toBeNull()
    const names = [...document.querySelectorAll('.wf-stage-name')].map((name) => name.textContent)
    expect(names).toEqual(['05-a', '10-x', '15-b', '20-y'])
  })

  it('"Add to canvas" asks the server for a node, and one click at a time', async () => {
    let answer!: (value: typeof mutation) => void
    const place = vi.spyOn(api, 'placeStage').mockReturnValue(new Promise((resolve) => (answer = resolve)))
    renderNode({ node: withFolders('15-b'), stages: okStages, outputs: [] })
    await screen.findByTestId('stage-folder-15-b')

    const add = button('Add stage folder 15-b to the canvas')
    fireEvent.click(add)
    fireEvent.click(add)
    expect(place).toHaveBeenCalledTimes(1)
    expect(place).toHaveBeenCalledWith('demo', 'a', '15-b')

    await act(async () => answer(mutation))
    fireEvent.click(add)
    expect(place).toHaveBeenCalledTimes(2)
  })

  it('shows the refusal of "Add to canvas" as a toast, and a new click can send it again', async () => {
    const place = vi
      .spyOn(api, 'placeStage')
      .mockRejectedValueOnce(new ApiError(404, 'not_found', "No stage folder '15-b'"))
      .mockResolvedValueOnce(mutation)
    renderNode({ node: withFolders('15-b'), stages: [], outputs: [] })
    await screen.findByTestId('stage-folder-15-b')

    fireEvent.click(button('Add stage folder 15-b to the canvas'))
    await act(async () => {})
    expect(useToastStore.getState().toasts.map((toast) => toast.message)).toEqual(["No stage folder '15-b'"])
    fireEvent.click(button('Add stage folder 15-b to the canvas'))
    await act(async () => {})
    expect(place).toHaveBeenCalledTimes(2)
  })

  it('deletes the folder after the confirm that says undo restores it', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const remove = vi.spyOn(api, 'deleteStage').mockResolvedValue(mutation)
    renderNode({ node: withFolders('15-b'), stages: okStages, outputs: [] })
    await screen.findByTestId('stage-folder-15-b')

    fireEvent.click(button('Delete stage folder 15-b'))
    expect(confirm).toHaveBeenCalledWith(`Delete stage "15-b"? ${CONFIRM}`)
    expect(remove).toHaveBeenCalledWith('demo', 'a', '15-b')
    await act(async () => {})
  })

  it('keeps the folder when the confirm is refused', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const remove = vi.spyOn(api, 'deleteStage')
    renderNode({ node: withFolders('15-b'), stages: [], outputs: [] })
    await screen.findByTestId('stage-folder-15-b')

    fireEvent.click(button('Delete stage folder 15-b'))
    expect(remove).not.toHaveBeenCalled()
  })

  it('a stage row asks the same confirm', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    renderNode({ node: agent, stages: okStages, outputs: [] })
    await screen.findByTestId(`node-${stages[0].id}`)

    fireEvent.click(button('Delete 10-x'))
    expect(confirm).toHaveBeenCalledWith(`Delete stage "10-x"? ${CONFIRM}`)
  })

  it('shows "no stages yet" only with no row of either kind', async () => {
    const { unmount } = renderNode({ node: agent, stages: [], outputs: [] })
    expect(await screen.findByText('no stages yet')).toBeTruthy()
    unmount()
    renderNode({ node: withFolders('15-b'), stages: [], outputs: [] })
    await screen.findByTestId('stage-folder-15-b')
    expect(screen.queryByText('no stages yet')).toBeNull()
  })

  it('moves a stage over a folder row in the middle: the order has every folder', async () => {
    const reorder = vi.spyOn(api, 'reorderStages').mockResolvedValue(mutation)
    renderNode({ node: { ...withFolders('15-b'), stage_folders: ['10-x', '15-b', '20-y'] }, stages: okStages, outputs: [] })
    await screen.findByTestId('stage-folder-15-b')

    fireEvent.click(button('Move 10-x down'))
    expect(reorder).toHaveBeenLastCalledWith('demo', 'a', ['15-b', '10-x', '20-y'])
    fireEvent.click(button('Move 20-y up'))
    expect(reorder).toHaveBeenLastCalledWith('demo', 'a', ['10-x', '20-y', '15-b'])
    await act(async () => {})
  })

  it('disables up and down at the ends of the full list, not of the stage nodes', async () => {
    const { unmount } = renderNode({
      node: { ...withFolders('05-a', '40-z'), stage_folders: ['05-a', '10-x', '20-y', '40-z'] },
      stages: okStages,
      outputs: [],
    })
    await screen.findByTestId('stage-folder-05-a')
    expect(button('Move 10-x up').disabled).toBe(false)
    expect(button('Move 20-y down').disabled).toBe(false)
    unmount()

    renderNode({ node: { ...withFolders('15-b'), stage_folders: ['10-x', '15-b', '20-y'] }, stages: okStages, outputs: [] })
    await screen.findByTestId('stage-folder-15-b')
    expect(button('Move 10-x up').disabled).toBe(true)
    expect(button('Move 10-x down').disabled).toBe(false)
    expect(button('Move 20-y up').disabled).toBe(false)
    expect(button('Move 20-y down').disabled).toBe(true)
  })

  describe('with a stage whose folder is gone', () => {
    const stage = (name: string, status: NodeView['status'] = 'ok') =>
      node({ id: `agents/a/workflow/${name}`, path: `agents/a/workflow/${name}`, label: name, status })
    const threeStages = [stage('10-a'), stage('20-b', 'missing'), stage('30-c')]

    it('skips it: the order holds only the folders on the disk', async () => {
      const reorder = vi.spyOn(api, 'reorderStages').mockResolvedValue(mutation)
      renderNode({ node: { ...agent, stage_folders: ['10-a', '30-c'] }, stages: threeStages, outputs: [] })
      await screen.findByTestId('node-agents/a/workflow/30-c')

      fireEvent.click(button('Move 30-c up'))
      expect(reorder).toHaveBeenLastCalledWith('demo', 'a', ['30-c', '10-a'])
      fireEvent.click(button('Move 10-a down'))
      expect(reorder).toHaveBeenLastCalledWith('demo', 'a', ['30-c', '10-a'])
      expect(button('Move 10-a up').disabled).toBe(true)
      expect(button('Move 30-c down').disabled).toBe(true)
      await act(async () => {})
    })

    it('gives that row no working up or down, and the title says why', async () => {
      const reorder = vi.spyOn(api, 'reorderStages')
      renderNode({ node: { ...agent, stage_folders: ['10-a', '30-c'] }, stages: threeStages, outputs: [] })
      await screen.findByTestId('node-agents/a/workflow/20-b')

      for (const name of ['Move 20-b up', 'Move 20-b down']) {
        expect(button(name).disabled).toBe(true)
        expect(button(name).title).toBe('This stage cannot move: no folder has this exact name on the disk.')
        fireEvent.click(button(name))
      }
      expect(reorder).not.toHaveBeenCalled()
      expect(button('Move 10-a down').title).toBe('')
    })

    it('treats another spelling on the disk as no folder', async () => {
      renderNode({
        node: { ...withFolders('20-B'), stage_folders: ['10-a', '20-B', '30-c'] },
        stages: threeStages,
        outputs: [],
      })
      await screen.findByTestId('stage-folder-20-B')
      expect(button('Move 20-b up').disabled).toBe(true)
      expect(button('Move 20-b down').disabled).toBe(true)
    })

    it('keeps up and down on a missing stage whose folder exists: only rules.md is gone', async () => {
      const reorder = vi.spyOn(api, 'reorderStages').mockResolvedValue(mutation)
      renderNode({ node: { ...agent, stage_folders: ['10-a', '20-b', '30-c'] }, stages: threeStages, outputs: [] })
      await screen.findByTestId('node-agents/a/workflow/20-b')

      expect(button('Move 20-b up').title).toBe('')
      fireEvent.click(button('Move 20-b up'))
      expect(reorder).toHaveBeenCalledWith('demo', 'a', ['20-b', '10-a', '30-c'])
      await act(async () => {})
    })
  })

  it('shows the refusal of a reorder as a toast', async () => {
    const message = "The order cannot change: the workflow holds folders with no stage number ('drafts')."
    vi.spyOn(api, 'reorderStages').mockRejectedValue(new ApiError(400, 'invalid_name', message))
    renderNode({ node: { ...agent, stage_folders: ['10-x', '20-y'], stages_error: message }, stages: okStages, outputs: [] })
    await screen.findByTestId(`node-${stages[0].id}`)

    fireEvent.click(button('Move 10-x down'))
    await act(async () => {})
    expect(useToastStore.getState().toasts.map((toast) => toast.message)).toEqual([message])
  })

  it('shows "+" after each row but the last and inserts after the number of the row', async () => {
    const create = vi.spyOn(api, 'createStage').mockResolvedValue(mutation)
    vi.spyOn(window, 'prompt').mockReturnValue('new')
    renderNode({ node: withFolders('15-b'), stages: okStages, outputs: [] })
    await screen.findByTestId('stage-folder-15-b')

    const inserts = screen.getAllByTitle('Insert a stage here')
    expect(inserts).toHaveLength(2)
    fireEvent.click(inserts[1])
    expect(create).toHaveBeenLastCalledWith('demo', 'a', 'new', 15)
    fireEvent.click(inserts[0])
    expect(create).toHaveBeenLastCalledWith('demo', 'a', 'new', 10)
    await act(async () => {})
  })

  it('shows that a run is running the folder', async () => {
    useRunStore.getState().upsertRun({ ...run, stages: [stageState('15-b', 'running')] })
    renderNode({ node: withFolders('15-b'), stages: [], outputs: [] })

    const row = await screen.findByTestId('stage-folder-15-b')
    expect(row.className).toContain('wf-stage-row-running')
    expect(within(row).getByText('running')).toBeTruthy()
  })

  it('shows stages_error in words, and the rows stay', async () => {
    const message = "No run can start: the workflow of 'a' holds folders with no stage number ('drafts')."
    renderNode({ node: { ...withFolders('15-b'), stages_error: message }, stages: okStages, outputs: [] })

    expect(await screen.findByText('Workflow error')).toBeTruthy()
    const note = screen.getByText(message).closest('[role="note"]')
    expect(note?.getAttribute('title')).toBe(message)
    expect(screen.getByTestId('stage-folder-15-b')).toBeTruthy()
  })

  it('has React Flow measure the card again when a folder row becomes a stage row, and only then', async () => {
    const element = (data: AgentNodeData) => (
      <ReactFlowProvider>
        <AgentNode {...baseProps(data)} />
      </ReactFlowProvider>
    )
    const { rerender } = render(element({ node: withFolders('20-y'), stages: [stages[0]], outputs: [] }))
    await screen.findByTestId('stage-folder-20-y')
    updateNodeInternals.mockClear()

    rerender(element({ node: withFolders('20-y'), stages: [stages[0]], outputs: [] }))
    expect(updateNodeInternals).not.toHaveBeenCalled()

    rerender(element({ node: agent, stages: okStages, outputs: [] }))
    expect(updateNodeInternals).toHaveBeenCalledTimes(1)
    expect(updateNodeInternals).toHaveBeenCalledWith('agents/a')
  })

  it('has React Flow measure the card again when a stage row and a folder row swap places', async () => {
    const element = (data: AgentNodeData) => (
      <ReactFlowProvider>
        <AgentNode {...baseProps(data)} />
      </ReactFlowProvider>
    )
    const placed = (path: string) => node({ id: 'n1', path, label: path.split('/').pop() })
    const { rerender } = render(
      element({ node: withFolders('20-y'), stages: [placed('agents/a/workflow/10-x')], outputs: [] }),
    )
    await screen.findByTestId('stage-folder-20-y')
    updateNodeInternals.mockClear()

    // One stage node, one folder row, and the card keeps its size.
    rerender(element({ node: withFolders('10-y'), stages: [placed('agents/a/workflow/20-x')], outputs: [] }))
    expect(updateNodeInternals).toHaveBeenCalledTimes(1)
    expect(updateNodeInternals).toHaveBeenCalledWith('agents/a')
  })

  it('shows no error line when the agent has none', async () => {
    renderNode({ node: agent, stages: okStages, outputs: [] })
    await screen.findByTestId(`node-${stages[0].id}`)
    expect(screen.queryByText('Workflow error')).toBeNull()
  })
})

describe('AgentNode Output rows from the keyboard', () => {
  beforeEach(() => {
    useWindowStore.getState().reset()
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue(noModel)
  })

  const openPaths = () => Object.keys(useWindowStore.getState().windows)

  it('puts each Output row in the Tab order with a name that says what it is', async () => {
    renderNode({ node: agent, stages: [], outputs })

    const made = await screen.findByRole('button', { name: 'Output report.md, run r1' })
    const placeholder = screen.getByRole('button', { name: 'Output draft.md, not produced yet' })
    expect(made.tabIndex).toBe(0)
    expect(placeholder.tabIndex).toBe(0)
    made.focus()
    expect(document.activeElement).toBe(made)
  })

  it('Enter selects the Output and opens its file', async () => {
    renderNode({ node: agent, stages: [], outputs })
    const row = await screen.findByTestId(`node-${outputs[0].id}`)

    fireEvent.keyDown(row, { key: 'Enter' })

    expect(useCanvasStore.getState().selectedNodeId).toBe(outputs[0].id)
    expect(openPaths()).toEqual(['agents/a/runs/r1/report.md'])
    expect(row.getAttribute('aria-current')).toBe('true')
  })

  it('Enter on a placeholder selects it and opens nothing', async () => {
    renderNode({ node: agent, stages: [], outputs })
    const row = await screen.findByTestId(`node-${outputs[1].id}`)

    fireEvent.keyDown(row, { key: 'Enter' })

    expect(useCanvasStore.getState().selectedNodeId).toBe(outputs[1].id)
    expect(openPaths()).toEqual([])
  })

  it('Space selects the Output and opens nothing', async () => {
    renderNode({ node: agent, stages: [], outputs })
    const row = await screen.findByTestId(`node-${outputs[0].id}`)

    fireEvent.keyDown(row, { key: ' ' })

    expect(useCanvasStore.getState().selectedNodeId).toBe(outputs[0].id)
    expect(openPaths()).toEqual([])
  })

  it('a key on an Output row reaches neither the agent card nor the document, where React Flow deletes the selected node', async () => {
    const onCard = vi.fn()
    const onDocument = vi.fn()
    document.addEventListener('keydown', onDocument)
    render(
      <ReactFlowProvider>
        {/* In the place of React Flow's node wrapper, which selects its node on Enter and Space. */}
        <div onKeyDown={onCard}>
          <AgentNode {...baseProps({ node: agent, stages: [], outputs })} />
        </div>
      </ReactFlowProvider>,
    )
    const row = await screen.findByTestId(`node-${outputs[0].id}`)

    for (const key of ['Enter', ' ', 'Delete', 'Backspace']) fireEvent.keyDown(row, { key })
    document.removeEventListener('keydown', onDocument)

    expect(onCard).not.toHaveBeenCalled()
    expect(onDocument).not.toHaveBeenCalled()
    // React Flow's own guard for the keys that pass: it ignores a key whose
    // target is inside `.nokey` (the arrow keys move no node).
    expect(row.closest('.nokey')).toBe(row)
  })

  it('a click still selects only, and a double-click still opens', async () => {
    renderNode({ node: agent, stages: [], outputs })
    const row = await screen.findByTestId(`node-${outputs[0].id}`)

    fireEvent.click(row)
    expect(useCanvasStore.getState().selectedNodeId).toBe(outputs[0].id)
    expect(openPaths()).toEqual([])
    fireEvent.doubleClick(row)
    expect(openPaths()).toEqual(['agents/a/runs/r1/report.md'])
  })
})

import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { AppSettings } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useRunStore } from '../store/runStore'
import { AgentSettings } from './AgentSettings'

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
  stage_folders: [],
  stages_not_on_canvas: [],
  stages_error: null,
}

const APP: AppSettings = {
  version: 1,
  defaults: {
    copilot_path: null,
    agent_model: 'gpt-5',
    assistant_model: null,
    stage_time_limit_minutes: 20,
    turn_time_limit_minutes: 15,
    script_timeout_s: 120,
    script_output_cap_bytes: 65536,
    history_max_entries: 2000,
    history_max_bytes: 268435456,
    history_blob_cap_bytes: 8388608,
    history_mirror_cap_bytes: 1048576,
  },
}

const EMPTY = { project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_declared: [] } }

beforeEach(() => {
  useCanvasStore.getState().reset()
  useCanvasStore.setState({ projectId: 'demo', nodes: [agent], edges: [] })
  useRunStore.getState().resetRuns()
  useAppStore.setState({ settings: APP })
  vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ model: null, time_limit_minutes: null, outputs: [], append_output: null })
  vi.spyOn(api, 'listAgentRuns').mockResolvedValue({ runs: [] })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function renderSettings() {
  const update = vi
    .spyOn(api, 'updateAgentSettings')
    .mockResolvedValue(EMPTY as unknown as Awaited<ReturnType<typeof api.updateAgentSettings>>)
  render(<AgentSettings projectId="demo" agent={agent} onOpenSettings={() => {}} />)
  return update
}

describe('AgentSettings', () => {
  it('the Copilot model field saves the model alone, and a blank field saves null', async () => {
    const update = renderSettings()
    const field = (await screen.findByLabelText('Copilot model')) as HTMLInputElement
    // The placeholder is the app default, so a blank field says what it uses.
    expect(field.placeholder).toBe('gpt-5')
    fireEvent.change(field, { target: { value: ' claude-sonnet-4.5 ' } })
    fireEvent.blur(field)
    expect(update).toHaveBeenLastCalledWith('demo', 'a', { model: 'claude-sonnet-4.5' })
    fireEvent.change(field, { target: { value: '' } })
    fireEvent.blur(field)
    expect(update).toHaveBeenLastCalledWith('demo', 'a', { model: null })
  })

  it('the time limit field saves the time limit alone, in minutes', async () => {
    const update = renderSettings()
    const field = (await screen.findByLabelText('Time limit (minutes)')) as HTMLInputElement
    expect(field.placeholder).toBe('20')
    fireEvent.change(field, { target: { value: '45' } })
    fireEvent.blur(field)
    expect(update).toHaveBeenLastCalledWith('demo', 'a', { time_limit_minutes: 45 })
  })

  it('refuses a time limit out of 1 to 600 and sends nothing', async () => {
    const update = renderSettings()
    const field = await screen.findByLabelText('Time limit (minutes)')
    fireEvent.change(field, { target: { value: '601' } })
    fireEvent.blur(field)
    expect(update).not.toHaveBeenCalled()
    expect(screen.getByRole('alert').textContent).toBe(
      'The time limit must be a whole number of minutes from 1 to 600. Leave it blank to use the app default.',
    )
  })

  it('refuses text that the number field cannot hold ("1e"): it is not a blank field, and nothing is sent', async () => {
    vi.spyOn(api, 'getAgentSettings').mockResolvedValue({ model: null, time_limit_minutes: 30, outputs: [], append_output: null })
    const update = renderSettings()
    const field = (await screen.findByLabelText('Time limit (minutes)')) as HTMLInputElement
    await vi.waitFor(() => expect(field.value).toBe('30'))
    // A number field reports text it cannot take as '' with `badInput` set.
    Object.defineProperty(field, 'validity', { value: { badInput: true }, configurable: true })
    fireEvent.change(field, { target: { value: '' } })
    fireEvent.blur(field)
    expect(update).not.toHaveBeenCalled()
    expect(screen.getByRole('alert').textContent).toBe(
      'The time limit must be a whole number of minutes from 1 to 600. Leave it blank to use the app default.',
    )
  })

  it('Run needs no model: an agent with no model runs with the default', async () => {
    renderSettings()
    const run = (await screen.findByTestId('run-button')) as HTMLButtonElement
    expect(run.disabled).toBe(false)
  })
})

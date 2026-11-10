import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { ReactFlowProvider, type NodeProps } from 'reactflow'

import type { NodeView } from '../../api/types'
import { useAppStore } from '../../store/appStore'
import { useShellStore } from '../../store/shellStore'
import { useWindowStore } from '../../store/windowStore'
import { openArea } from '../../windows/placement'
import { ObjectNode, type ObjectNodeData } from './ObjectNode'

const node = (overrides: Partial<NodeView>): NodeView => ({
  id: 'x',
  type: 'script',
  path: 'agents/a/workspace/tool.py',
  position: { x: 0, y: 0 },
  parent: null,
  label: 'tool.py',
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

function renderNode(view: NodeView) {
  const props = { data: { node: view } } as NodeProps<ObjectNodeData>
  render(
    <ReactFlowProvider>
      <ObjectNode {...props} />
    </ReactFlowProvider>,
  )
}

const runtime = (sandbox: boolean) => ({ projects_root: 'C:\\Wocai\\projects', sandbox, copilot_version: null })

beforeEach(() => {
  useShellStore.setState({ runScript: null })
  useWindowStore.getState().reset()
  // Mode off: the one mode with script runs.
  useAppStore.setState({ runtime: runtime(false) })
})
afterEach(() => {
  cleanup()
  useAppStore.setState({ runtime: null })
})

describe('ObjectNode', () => {
  it('a script of an agent has a Run button that opens the Run dialog', () => {
    renderNode(node({}))
    fireEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(useShellStore.getState().runScript).toEqual({ agent: 'a', path: 'agents/a/workspace/tool.py' })
  })

  it('Run is disabled while an open window of the script holds unsaved text', () => {
    useWindowStore.getState().open('agents/a/workspace/tool.py', openArea())
    useWindowStore.getState().setDirty('agents/a/workspace/tool.py', true)
    renderNode(node({}))
    const run = screen.getByRole('button', { name: 'Run' }) as HTMLButtonElement
    expect(run.disabled).toBe(true)
    expect(run.title).toBe('Save the file first')
  })

  it('an input, a script outside agents/ and a missing script have none', () => {
    renderNode(node({ type: 'input', path: 'files/tool.py' }))
    renderNode(node({ path: 'files/tool.py' }))
    renderNode(node({ status: 'missing' }))
    expect(screen.queryByRole('button', { name: 'Run' })).toBeNull()
  })

  it('in sandbox mode, and while the runtime loads, a script of an agent has no Run button', () => {
    useAppStore.setState({ runtime: runtime(true) })
    renderNode(node({}))
    expect(screen.queryByRole('button', { name: 'Run' })).toBeNull()
    cleanup()

    useAppStore.setState({ runtime: null })
    renderNode(node({}))
    expect(screen.queryByRole('button', { name: 'Run' })).toBeNull()
  })
})

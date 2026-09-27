import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { ReactFlowProvider, type NodeProps } from 'reactflow'

import type { NodeView } from '../../api/types'
import { useShellStore } from '../../store/shellStore'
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
  pin: null,
  resolved_path: null,
  template_error: null,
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

beforeEach(() => useShellStore.setState({ runScript: null }))
afterEach(() => cleanup())

describe('ObjectNode', () => {
  it('a script of an agent has a Run button that opens the Run dialog', () => {
    renderNode(node({}))
    fireEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(useShellStore.getState().runScript).toEqual({ agent: 'a', path: 'agents/a/workspace/tool.py' })
  })

  it('an input, a script outside agents/ and a missing script have none', () => {
    renderNode(node({ type: 'input', path: 'files/tool.py' }))
    renderNode(node({ path: 'files/tool.py' }))
    renderNode(node({ status: 'missing' }))
    expect(screen.queryByRole('button', { name: 'Run' })).toBeNull()
  })
})

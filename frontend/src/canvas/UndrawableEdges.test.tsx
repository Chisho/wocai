import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { EdgeView, MutationResponse } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { UndrawableEdges } from './UndrawableEdges'

const lost: EdgeView = {
  id: 'e3',
  type: 'chain',
  source: 'out:agents/gone:r.md',
  target: 'agents/also-gone',
  status: 'missing',
}

const answer: MutationResponse = {
  project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, agents_not_on_canvas: [], agents_not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 },
  edge_id: null, renamed: {},
  node_id: null,
}

beforeEach(() => {
  useCanvasStore.getState().reset()
  vi.restoreAllMocks()
})

afterEach(() => cleanup())

describe('UndrawableEdges', () => {
  it('renders nothing when every edge can be drawn', () => {
    const { container } = render(<UndrawableEdges projectId="demo" edges={[]} />)
    expect(container.firstChild).toBeNull()
  })

  it('lists an edge with no drawable end and deletes it through the API after a confirm', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    let settle!: (value: MutationResponse) => void
    const disconnect = vi
      .spyOn(api, 'disconnect')
      .mockReturnValue(new Promise((resolve) => (settle = resolve)))
    render(<UndrawableEdges projectId="demo" edges={[lost]} />)

    expect(screen.getByRole('status', { name: 'Connections that cannot be drawn' }).textContent).toContain(
      '1 connection cannot be drawn',
    )
    expect(screen.getByText('out:agents/gone:r.md → agents/also-gone')).toBeTruthy()
    const button = screen.getByRole('button', { name: /Delete connection/ }) as HTMLButtonElement
    fireEvent.click(button)
    fireEvent.click(button)
    expect(disconnect).toHaveBeenCalledTimes(1)
    expect(disconnect).toHaveBeenCalledWith('demo', 'e3')
    expect(button.disabled).toBe(true)

    await act(async () => settle(answer))
    expect(button.disabled).toBe(false)
  })

  it('keeps the edge when the confirm is refused', () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    const disconnect = vi.spyOn(api, 'disconnect')
    render(<UndrawableEdges projectId="demo" edges={[lost]} />)
    fireEvent.click(screen.getByRole('button', { name: /Delete connection/ }))
    expect(disconnect).not.toHaveBeenCalled()
  })
})

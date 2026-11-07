import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { MutationResponse, NodeView } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { useShellStore } from '../store/shellStore'
import { PaletteCapsule } from './PaletteCapsule'

const AGENT: NodeView = {
  id: 'n-agent',
  type: 'agent',
  label: 'extractor',
  path: 'agents/extractor',
  position: { x: 100, y: 50 },
  parent: null,
  status: 'ok',
  description: null,
  resolved_path: null,
  stale: null,
  template_error: null,
  stage_folders: [],
  stages_not_on_canvas: [],
  stages_error: null,
}

// Only the parts of a mutation answer that the canvas store reads.
const DONE = { project: { id: 'demo', canvas: { nodes: [AGENT], edges: [] } } } as unknown as MutationResponse

beforeEach(() => {
  useCanvasStore.getState().reset()
  useShellStore.setState({ paletteMode: 'collapsed', canvasCenter: () => ({ x: 10, y: 20 }) })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const toolbar = () => screen.getByRole('toolbar', { name: 'Palette' })
const item = (name: string) => screen.getByRole('button', { name: new RegExp(`^${name}:`) })

describe('PaletteCapsule (Palette.md, collapsed)', () => {
  it('is one toolbar: Expand palette, then Input, Agent, Stage and Script, each named with its hint', () => {
    render(<PaletteCapsule projectId="demo" />)
    const buttons = within(toolbar()).getAllByRole('button')
    expect(buttons[0].getAttribute('aria-label')).toBe('Expand palette')
    expect(buttons.slice(1).map((b) => b.getAttribute('aria-label')?.split(':')[0])).toEqual([
      'Input',
      'Agent',
      'Stage',
      'Script',
    ])
    expect(item('Agent').getAttribute('aria-label')).toBe('Agent: Drag onto empty canvas.')
    for (const button of buttons) expect(button.getAttribute('title')).toBe(button.getAttribute('aria-label'))
  })

  it('is one Tab stop; the arrow keys, Home and End move the focus, wrapping', () => {
    render(<PaletteCapsule projectId="demo" />)
    const buttons = within(toolbar()).getAllByRole('button')
    expect(buttons.map((b) => b.tabIndex)).toEqual([0, -1, -1, -1, -1])
    buttons[0].focus()
    fireEvent.keyDown(buttons[0], { key: 'ArrowRight' })
    expect(document.activeElement).toBe(buttons[1])
    fireEvent.keyDown(buttons[1], { key: 'End' })
    expect(document.activeElement).toBe(buttons[4])
    fireEvent.keyDown(buttons[4], { key: 'ArrowRight' })
    expect(document.activeElement).toBe(buttons[0])
    expect(buttons.map((b) => b.tabIndex)).toEqual([0, -1, -1, -1, -1])
  })

  it('Enter on Agent asks for a name and adds the agent at the canvas center', () => {
    vi.spyOn(window, 'prompt').mockReturnValue('extractor')
    const create = vi.spyOn(api, 'createAgent').mockResolvedValue(DONE)
    render(<PaletteCapsule projectId="demo" />)
    fireEvent.click(item('Agent'))
    expect(create).toHaveBeenCalledWith('demo', 'extractor', { x: 10, y: 20 })
  })

  it('with no agent selected, Stage and Script are disabled for Enter and say why (R21), and still drag', () => {
    const create = vi.spyOn(api, 'createStage')
    render(<PaletteCapsule projectId="demo" />)
    for (const name of ['Stage', 'Script']) {
      expect(item(name).getAttribute('aria-disabled')).toBe('true')
      expect(item(name).getAttribute('title')).toMatch(/select an agent first/)
      expect(item(name).getAttribute('draggable')).toBe('true')
    }
    fireEvent.click(item('Stage'))
    expect(create).not.toHaveBeenCalled()
  })

  it('with an agent selected, Stage and Script are added to it', () => {
    useCanvasStore.setState({ nodes: [AGENT], selectedNodeId: AGENT.id })
    const prompt = vi.spyOn(window, 'prompt')
    const stage = vi.spyOn(api, 'createStage').mockResolvedValue(DONE)
    const script = vi.spyOn(api, 'createScript').mockResolvedValue(DONE)
    render(<PaletteCapsule projectId="demo" />)
    expect(item('Stage').getAttribute('aria-disabled')).toBeNull()
    prompt.mockReturnValue('extract')
    fireEvent.click(item('Stage'))
    expect(stage).toHaveBeenCalledWith('demo', 'extractor', 'extract')
    prompt.mockReturnValue('tool')
    fireEvent.click(item('Script'))
    expect(script).toHaveBeenCalledWith('demo', 'agents/extractor/workspace', 'tool', { x: 300, y: 110 })
  })

  it('Input opens the file picker; the chosen files are imported with a node at the canvas center', () => {
    const click = vi.spyOn(HTMLInputElement.prototype, 'click').mockImplementation(() => {})
    const importFiles = vi.spyOn(api, 'importFiles').mockResolvedValue(DONE)
    render(<PaletteCapsule projectId="demo" />)
    fireEvent.click(item('Input'))
    expect(click).toHaveBeenCalledTimes(1)
    const file = new File(['a,b\n'], 'data.csv', { type: 'text/csv' })
    fireEvent.change(screen.getByTestId('palette-files'), { target: { files: [file] } })
    expect(importFiles).toHaveBeenCalledWith('demo', [{ file, path: 'data.csv' }], { place: { x: 10, y: 20 } })
  })

  it('Expand palette expands it', () => {
    render(<PaletteCapsule projectId="demo" />)
    fireEvent.click(screen.getByRole('button', { name: 'Expand palette' }))
    expect(useShellStore.getState().paletteMode).toBe('expanded')
  })

  it('a drag of Agent carries the object type for the canvas drop', () => {
    render(<PaletteCapsule projectId="demo" />)
    const setData = vi.fn()
    fireEvent.dragStart(item('Agent'), { dataTransfer: { setData, effectAllowed: 'none' } })
    expect(setData).toHaveBeenCalledWith('application/wocai-object', 'agent')
    expect(setData).toHaveBeenCalledWith('application/wocai-object-kind:agent', '')
  })
})

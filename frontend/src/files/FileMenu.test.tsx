import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { MutationResponse, NodeView } from '../api/types'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { FileMenu } from './FileMenu'

const mutation: MutationResponse = {
  project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 },
  edge_id: null,
  node_id: null,
  renamed: {},
}

const input: NodeView = {
  id: 'n1',
  type: 'input',
  label: 'data.csv',
  path: 'files/data.csv',
  status: 'ok',
  description: null,
  parent: null,
  pin: null,
  position: { x: 0, y: 0 },
  resolved_path: null,
  template_error: null,
}

const script: NodeView = {
  ...input,
  id: 'n2',
  type: 'script',
  label: 'tool.py',
  path: 'agents/a/workspace/tool.py',
}

const target = (path: string) => ({ path, kind: 'file' as const, x: 10, y: 10 })

beforeEach(() => {
  useCanvasStore.getState().reset()
  useCanvasStore.setState({
    projectId: 'demo',
    nodes: [input, script],
    notDeclared: ['agents/a/runs/r1/out/report.md'],
  })
  useAppStore.setState({ runtime: null })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FileMenu', () => {
  it('promotes a file that nothing declared: it sends append_output (R11)', () => {
    const spy = vi.spyOn(api, 'updateAgentSettings').mockResolvedValue(mutation)
    render(<FileMenu projectId="demo" target={target('agents/a/runs/r1/out/report.md')} onClose={() => {}} onDeleted={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Promote to output template' }))
    expect(spy).toHaveBeenCalledWith('demo', 'a', {
      append_output: { name: 'out/report.md', description: '', pin: null },
    })
  })

  it('offers no promote for a file that is declared', () => {
    render(<FileMenu projectId="demo" target={target('agents/a/runs/r1/final.md')} onClose={() => {}} onDeleted={() => {}} />)
    expect(screen.queryByRole('menuitem', { name: 'Promote to output template' })).toBeNull()
  })

  it('deletes a file that an Input node shows together with its node: delete_backing (D5)', () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const remove = vi.spyOn(api, 'removeNode').mockResolvedValue(mutation)
    const deleteFile = vi.spyOn(api, 'deleteFile')
    render(<FileMenu projectId="demo" target={target('files/data.csv')} onClose={() => {}} onDeleted={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Delete' }))
    expect(window.confirm).toHaveBeenCalledWith('Delete data.csv? Its Input node goes too. You can undo this.')
    expect(remove).toHaveBeenCalledWith('demo', 'n1', true)
    expect(deleteFile).not.toHaveBeenCalled()
  })

  it('deletes a file that a Script node shows together with its node, in one call (D5)', () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const remove = vi.spyOn(api, 'removeNode').mockResolvedValue(mutation)
    const deleteFile = vi.spyOn(api, 'deleteFile')
    render(<FileMenu projectId="demo" target={target('agents/a/workspace/tool.py')} onClose={() => {}} onDeleted={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Delete' }))
    expect(window.confirm).toHaveBeenCalledWith('Delete tool.py? Its Script node goes too. You can undo this.')
    expect(remove).toHaveBeenCalledTimes(1)
    expect(remove).toHaveBeenCalledWith('demo', 'n2', true)
    expect(deleteFile).not.toHaveBeenCalled()
  })

  it('deletes a file with no node through the file route', () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    const deleteFile = vi.spyOn(api, 'deleteFile').mockResolvedValue(mutation)
    render(<FileMenu projectId="demo" target={target('files/other.txt')} onClose={() => {}} onDeleted={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Delete' }))
    expect(deleteFile).toHaveBeenCalledWith('demo', 'files/other.txt')
  })

  it('renames a file in its folder', () => {
    vi.spyOn(window, 'prompt').mockReturnValue('new.csv')
    const move = vi.spyOn(api, 'moveFile').mockResolvedValue(mutation)
    render(<FileMenu projectId="demo" target={target('files/data.csv')} onClose={() => {}} onDeleted={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Rename…' }))
    expect(move).toHaveBeenCalledWith('demo', 'files/data.csv', 'files/new.csv')
  })

  it('renames only where an import can go, and never a stage rules.md (F19)', () => {
    const rename = (path: string) => {
      const view = render(<FileMenu projectId="demo" target={target(path)} onClose={() => {}} onDeleted={() => {}} />)
      const item = screen.getByRole('menuitem', { name: 'Rename…' })
      const state = { disabled: item.getAttribute('aria-disabled'), reason: item.getAttribute('title') }
      view.unmount()
      return state
    }
    expect(rename('agents/a/workspace/tool.py').disabled).toBeNull()
    expect(rename('agents/a/workflow/10-x/scripts/helper.py').disabled).toBeNull()
    for (const path of ['agents/a/soul.md', 'agents/a/agent.json', 'environment/requirements.in']) {
      const state = rename(path)
      expect(state.disabled).toBe('true')
      expect(state.reason).toBe('A file can be renamed only in files/, or in the workspace or workflow folder of an agent.')
    }
    const rules = rename('agents/a/workflow/10-x/rules.md')
    expect(rules.disabled).toBe('true')
    expect(rules.reason).toBe('The rules.md of a stage has a fixed name.')
  })

  it('turns Delete off, with its reason, for the fixed names and the environment files', () => {
    const remove = (path: string) => {
      const view = render(<FileMenu projectId="demo" target={target(path)} onClose={() => {}} onDeleted={() => {}} />)
      const item = screen.getByRole('menuitem', { name: 'Delete' })
      const state = { disabled: item.getAttribute('aria-disabled'), reason: item.getAttribute('title') }
      view.unmount()
      return state
    }
    const agent = 'The agent.json and the soul.md of an agent cannot be deleted here. Delete the agent instead.'
    expect(remove('agents/a/agent.json')).toEqual({ disabled: 'true', reason: agent })
    expect(remove('agents/a/soul.md')).toEqual({ disabled: 'true', reason: agent })
    expect(remove('agents/a/workflow/10-x/rules.md')).toEqual({
      disabled: 'true',
      reason: 'The rules.md of a stage cannot be deleted here. Delete the stage instead.',
    })
    const environment = 'The Environment panel manages the files of the environment.'
    expect(remove('environment/requirements.in')).toEqual({ disabled: 'true', reason: environment })
    expect(remove('environment/logs/sync-1.log')).toEqual({ disabled: 'true', reason: environment })
  })

  it('keeps Delete for an ordinary file under files/ and under workspace/', () => {
    for (const path of ['files/other.txt', 'agents/a/workspace/scratch.py']) {
      const view = render(<FileMenu projectId="demo" target={target(path)} onClose={() => {}} onDeleted={() => {}} />)
      expect(screen.getByRole('menuitem', { name: 'Delete' }).getAttribute('aria-disabled')).toBeNull()
      view.unmount()
    }
  })

  it('shows the node of a file on the canvas, and is disabled when no node shows it', () => {
    const { unmount } = render(<FileMenu projectId="demo" target={target('files/data.csv')} onClose={() => {}} onDeleted={() => {}} />)
    fireEvent.click(screen.getByRole('menuitem', { name: 'Show on canvas' }))
    expect(useCanvasStore.getState().reveal).toBe('n1')
    unmount()
    render(<FileMenu projectId="demo" target={target('files/other.txt')} onClose={() => {}} onDeleted={() => {}} />)
    expect(screen.getByRole('menuitem', { name: 'Show on canvas' }).getAttribute('aria-disabled')).toBe('true')
  })

  it('closes on Escape and asks to give focus back', () => {
    const onClose = vi.fn()
    render(<FileMenu projectId="demo" target={target('files/data.csv')} onClose={onClose} onDeleted={() => {}} />)
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
    expect(onClose).toHaveBeenCalledWith(true)
  })
})

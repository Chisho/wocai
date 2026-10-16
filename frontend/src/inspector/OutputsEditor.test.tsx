import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { OutputEntry } from '../api/runTypes'
import type { MutationResponse } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { OutputsEditor } from './OutputsEditor'
import { validateOutputs } from './outputsForm'

const emptyMutation: MutationResponse = {
  project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 },
  edge_id: null, renamed: {},
  node_id: null,
}

const entry = (overrides: Partial<OutputEntry>): OutputEntry => ({
  name: 'report.md',
  description: '',
  pin: null,
  ...overrides,
})

beforeEach(() => {
  useCanvasStore.getState().reset()
  vi.restoreAllMocks()
})

afterEach(() => cleanup())

describe('validateOutputs', () => {
  it('accepts a well-formed template', () => {
    expect(validateOutputs([entry({ name: 'report.md' }), entry({ name: 'notes/summary.md' })])).toBeNull()
  })

  it('refuses a blank name', () => {
    expect(validateOutputs([entry({ name: '  ' })])).toMatch(/needs a file name/)
  })

  it('refuses two names that are the same once case-folded', () => {
    expect(validateOutputs([entry({ name: 'Report.md' }), entry({ name: 'report.md' })])).toMatch(/twice/)
  })

  it("refuses the runtime's own record names, case-folded", () => {
    expect(validateOutputs([entry({ name: 'RUN.JSON' })])).toMatch(/runtime's own record/)
    expect(validateOutputs([entry({ name: 'run-report.md' })])).toMatch(/runtime's own record/)
    expect(validateOutputs([entry({ name: 'run.log' })])).toMatch(/runtime's own record/)
  })
})

describe('OutputsEditor', () => {
  it('reorders and saves the whole list as one PATCH', async () => {
    const updateSpy = vi.spyOn(api, 'updateAgentSettings').mockResolvedValue(emptyMutation)
    render(
      <OutputsEditor
        projectId="demo"
        agentId="agents/a"
        slug="a"
        outputs={[entry({ name: 'a.md' }), entry({ name: 'b.md' })]}
      />,
    )

    fireEvent.click(screen.getByLabelText('Move a.md down'))
    expect((screen.getByTestId('output-name-0') as HTMLInputElement).value).toBe('b.md')
    expect((screen.getByTestId('output-name-1') as HTMLInputElement).value).toBe('a.md')

    fireEvent.click(screen.getByTestId('output-save'))
    expect(updateSpy).toHaveBeenCalledTimes(1)
    expect(updateSpy).toHaveBeenCalledWith('demo', 'a', {
      outputs: [entry({ name: 'b.md' }), entry({ name: 'a.md' })],
    })
    // The write goes through the one shared canvas store, the same as every
    // other mutation (SPEC §7) — proof the save didn't just fire the PATCH
    // but also fed the response back in.
    await vi.waitFor(() => expect(useCanvasStore.getState().projectId).toBe('demo'))
  })

  it('adds a row and disables Save until the new name is filled in', () => {
    const updateSpy = vi.spyOn(api, 'updateAgentSettings').mockResolvedValue(emptyMutation)
    render(<OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[]} />)

    fireEvent.click(screen.getByTestId('output-add'))
    expect(screen.getByText(/needs a file name/)).toBeTruthy()
    expect((screen.getByTestId('output-save') as HTMLButtonElement).disabled).toBe(true)

    fireEvent.change(screen.getByTestId('output-name-0'), { target: { value: 'report.md' } })
    expect((screen.getByTestId('output-save') as HTMLButtonElement).disabled).toBe(false)
    fireEvent.click(screen.getByTestId('output-save'))
    expect(updateSpy).toHaveBeenCalledWith('demo', 'a', { outputs: [entry({ name: 'report.md' })] })
  })

  it('blocks a save on a duplicate or reserved name without calling the server', () => {
    const updateSpy = vi.spyOn(api, 'updateAgentSettings').mockResolvedValue(emptyMutation)
    render(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[entry({ name: 'report.md' })]} />,
    )

    fireEvent.change(screen.getByTestId('output-name-0'), { target: { value: 'run.json' } })
    expect(screen.getByText(/runtime's own record/)).toBeTruthy()
    expect((screen.getByTestId('output-save') as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByTestId('output-save'))
    expect(updateSpy).not.toHaveBeenCalled()
  })

  it('leaves Save disabled until something actually changes', () => {
    vi.spyOn(api, 'updateAgentSettings').mockResolvedValue(emptyMutation)
    render(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[entry({ name: 'report.md' })]} />,
    )
    expect((screen.getByTestId('output-save') as HTMLButtonElement).disabled).toBe(true)
  })

  it('clears a pin through the pin route, by the confirmed name, not an unsaved rename', async () => {
    const pinSpy = vi.spyOn(api, 'pinOutput').mockResolvedValue(emptyMutation)
    render(
      <OutputsEditor
        projectId="demo"
        agentId="agents/a"
        slug="a"
        outputs={[entry({ name: 'report.md', pin: 'r1' })]}
      />,
    )

    // An unsaved rename must not change which output the pin route names.
    fireEvent.change(screen.getByTestId('output-name-0'), { target: { value: 'renamed.md' } })
    fireEvent.click(screen.getByText('Clear pin'))

    expect(pinSpy).toHaveBeenCalledWith('demo', 'out:agents/a:report.md', null)
    // The draft itself reflects the clear once it lands — "Clear pin" is
    // only ever shown for a pinned row.
    await vi.waitFor(() => expect(screen.queryByText('Clear pin')).toBeNull())
  })

  it('keeps an unsaved edit in another row when a pin is cleared (I-2)', async () => {
    vi.spyOn(api, 'pinOutput').mockResolvedValue(emptyMutation)
    const pinned = [entry({ name: 'a.md', pin: 'r1' }), entry({ name: 'b.md' })]
    const { rerender } = render(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={pinned} />,
    )

    fireEvent.change(screen.getByTestId('output-description-1'), { target: { value: 'unsaved' } })
    fireEvent.click(screen.getByText('Clear pin'))
    await vi.waitFor(() => expect(screen.queryByText('Clear pin')).toBeNull())

    // The canvas view the pin changed arrives: the server's template with
    // row 1's pin cleared, and row 2 as the server holds it.
    rerender(
      <OutputsEditor
        projectId="demo"
        agentId="agents/a"
        slug="a"
        outputs={[entry({ name: 'a.md' }), entry({ name: 'b.md' })]}
      />,
    )

    expect((screen.getByTestId('output-description-1') as HTMLInputElement).value).toBe('unsaved')
    expect(screen.queryByText('Template changed elsewhere.')).toBeNull()
    expect((screen.getByTestId('output-save') as HTMLButtonElement).disabled).toBe(false)
  })

  it('sends one write of agent.json at a time: Save and Clear pin wait for the answer', async () => {
    let answer!: (value: MutationResponse) => void
    const updateSpy = vi
      .spyOn(api, 'updateAgentSettings')
      .mockReturnValue(new Promise((resolve) => (answer = resolve)))
    const pinSpy = vi.spyOn(api, 'pinOutput').mockResolvedValue(emptyMutation)
    render(
      <OutputsEditor
        projectId="demo"
        agentId="agents/a"
        slug="a"
        outputs={[entry({ name: 'a.md', pin: 'r1' }), entry({ name: 'b.md' })]}
      />,
    )

    fireEvent.click(screen.getByLabelText('Move a.md down'))
    const save = screen.getByTestId('output-save') as HTMLButtonElement
    fireEvent.click(save)
    fireEvent.click(save)
    expect(updateSpy).toHaveBeenCalledTimes(1)
    expect(save.disabled).toBe(true)
    const clear = screen.getByText('Clear pin') as HTMLButtonElement
    expect(clear.disabled).toBe(true)
    fireEvent.click(clear)
    expect(pinSpy).not.toHaveBeenCalled()

    await act(async () => answer(emptyMutation))
    expect((screen.getByText('Clear pin') as HTMLButtonElement).disabled).toBe(false)
  })

  it('offers no "Clear pin" for a freshly added, unsaved row', () => {
    render(<OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[]} />)
    fireEvent.click(screen.getByTestId('output-add'))
    expect(screen.queryByText('Clear pin')).toBeNull()
  })

  it('reseeds silently when the live template changes and the draft is clean', () => {
    const { rerender } = render(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[entry({ name: 'a.md' })]} />,
    )
    expect((screen.getByTestId('output-name-0') as HTMLInputElement).value).toBe('a.md')

    // Nothing was typed here — the change came from elsewhere (the
    // Assistant, VS Code, another tab).
    rerender(
      <OutputsEditor
        projectId="demo"
        agentId="agents/a"
        slug="a"
        outputs={[entry({ name: 'a.md' }), entry({ name: 'b.md' })]}
      />,
    )
    expect(screen.getByTestId('output-name-1')).toBeTruthy()
    expect((screen.getByTestId('output-name-1') as HTMLInputElement).value).toBe('b.md')
    expect(screen.queryByText('Template changed elsewhere.')).toBeNull()
    // The reseed also moved the baseline, so Save stays disabled — nothing
    // this editor did differs from what it just adopted.
    expect((screen.getByTestId('output-save') as HTMLButtonElement).disabled).toBe(true)
  })

  it('shows "Template changed elsewhere" instead of clobbering a dirty draft', () => {
    const { rerender } = render(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[entry({ name: 'a.md' })]} />,
    )
    fireEvent.change(screen.getByTestId('output-description-0'), { target: { value: 'my own edit' } })

    rerender(
      <OutputsEditor
        projectId="demo"
        agentId="agents/a"
        slug="a"
        outputs={[entry({ name: 'a.md' }), entry({ name: 'b.md' })]}
      />,
    )

    expect(screen.getByText('Template changed elsewhere.')).toBeTruthy()
    // The dirty draft is untouched — still one row, still this editor's text.
    expect(screen.queryByTestId('output-name-1')).toBeNull()
    expect((screen.getByTestId('output-description-0') as HTMLInputElement).value).toBe('my own edit')
  })

  it('"Reload" discards the dirty draft and adopts the live template', () => {
    const { rerender } = render(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[entry({ name: 'a.md' })]} />,
    )
    fireEvent.change(screen.getByTestId('output-description-0'), { target: { value: 'my own edit' } })
    rerender(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[entry({ name: 'b.md' })]} />,
    )
    fireEvent.click(screen.getByText('Reload'))

    expect(screen.queryByText('Template changed elsewhere.')).toBeNull()
    expect((screen.getByTestId('output-name-0') as HTMLInputElement).value).toBe('b.md')
  })

  it('"Keep my edits" dismisses the banner and leaves the draft — the next save overwrites', async () => {
    const updateSpy = vi.spyOn(api, 'updateAgentSettings').mockResolvedValue(emptyMutation)
    const { rerender } = render(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[entry({ name: 'a.md' })]} />,
    )
    fireEvent.change(screen.getByTestId('output-description-0'), { target: { value: 'my own edit' } })
    rerender(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[entry({ name: 'b.md' })]} />,
    )
    fireEvent.click(screen.getByText('Keep my edits'))

    expect(screen.queryByText('Template changed elsewhere.')).toBeNull()
    expect((screen.getByTestId('output-description-0') as HTMLInputElement).value).toBe('my own edit')

    fireEvent.click(screen.getByTestId('output-save'))
    expect(updateSpy).toHaveBeenCalledWith('demo', 'a', {
      outputs: [{ name: 'a.md', description: 'my own edit', pin: null }],
    })
  })

  it("a save's own resulting live-template update never shows as a conflict against itself", async () => {
    vi.spyOn(api, 'updateAgentSettings').mockResolvedValue(emptyMutation)
    const { rerender } = render(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[entry({ name: 'a.md' })]} />,
    )
    fireEvent.change(screen.getByTestId('output-name-0'), { target: { value: 'renamed.md' } })
    fireEvent.click(screen.getByTestId('output-save'))
    await vi.waitFor(() => expect((screen.getByTestId('output-name-0') as HTMLInputElement).value).toBe('renamed.md'))

    // The canvas view catching up to the save this editor just made — the
    // same content, just arriving as a prop update a render later.
    rerender(
      <OutputsEditor projectId="demo" agentId="agents/a" slug="a" outputs={[entry({ name: 'renamed.md' })]} />,
    )
    expect(screen.queryByText('Template changed elsewhere.')).toBeNull()
  })
})

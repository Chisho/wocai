import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { FileContent, MutationResponse } from '../api/types'
import { useCanvasStore } from '../store/canvasStore'
import { useWindowStore } from '../store/windowStore'
import { FileWindow } from './FileWindow'
import { MinimizedFilesTray } from './MinimizedFilesTray'
import { WindowLayer } from './WindowLayer'

// The real `@uiw/react-codemirror` measures text with DOM APIs jsdom does not
// implement (`Range.getClientRects`) — harmless for a plain mount, but an
// actual edit crashes with an uncaught exception outside CodeMirror's own
// error handling. A plain textarea exercises every bit of `FileEditor`'s and
// `FileWindow`'s own logic (dirty tracking, save, the conflict guard) without
// depending on CodeMirror's real DOM measurement.
vi.mock('@uiw/react-codemirror', () => ({
  default: ({
    value,
    onChange,
    editable,
  }: {
    value: string
    onChange?: (text: string) => void
    editable?: boolean
  }) => (
    <textarea
      data-testid="editor-textarea"
      value={value}
      readOnly={editable === false}
      onChange={(event) => onChange?.(event.target.value)}
    />
  ),
}))

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal('ResizeObserver', ResizeObserverStub)
// Not implemented by this jsdom at all (TypeError: undefined is not a
// function) — the image pane needs both to turn a fetched Blob into a src.
URL.createObjectURL = vi.fn(() => 'blob:mock-url')
URL.revokeObjectURL = vi.fn()

const emptyMutation: MutationResponse = {
  project: { id: 'demo', canvas: { nodes: [], edges: [] }, unplaced: [] },
  edge_id: null,
  node_id: null,
}

function fileContent(overrides: Partial<FileContent> = {}): FileContent {
  return { path: 'agents/a/soul.md', text: 'hello', binary: false, sha: 'sha-1', ...overrides }
}

beforeEach(() => {
  useWindowStore.getState().reset()
  useCanvasStore.getState().reset()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FileWindow', () => {
  it('loads and shows the file once opened', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md')

    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)

    expect(screen.getByText('agents/a/soul.md')).toBeTruthy()
    expect(await screen.findByDisplayValue('hello')).toBeTruthy()
  })

  // Regression for the "large files can't scroll" bug: `react-rnd`'s own
  // default style hard-codes `display: inline-block` on this element, which
  // (being inline) always wins over `.file-window`'s CSS class `display:
  // flex` — breaking the whole flex column so `.file-window-body` sized to
  // its full content height instead of the window's own bounded height, with
  // no scrollbar able to reach whatever `overflow: hidden` then clipped.
  // jsdom cannot measure the resulting layout (no real box model), so this
  // only asserts the one thing that actually prevents the regression: the
  // element still gets an explicit `display: flex` inline, overriding
  // react-rnd's default.
  it('gives the Rnd root an explicit flex display, overriding react-rnd\'s own inline-block default', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md')

    const { container } = render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    const rndRoot = container.querySelector('.file-window') as HTMLElement
    expect(rndRoot).toBeTruthy()
    expect(rndRoot.style.display).toBe('flex')
    expect(rndRoot.style.flexDirection).toBe('column')
  })

  it('renders nothing for a path with no open window', () => {
    const { container } = render(<FileWindow projectId="demo" path="nope.md" />)
    expect(container.firstChild).toBeNull()
  })

  it('minimizing hides the window and shows a box in the canvas tray; the box restores it', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md')

    // The real app composes these two independently — `WindowLayer`'s own
    // portal for the floating window, `Canvas.tsx`'s `MinimizedFilesTray` for
    // its minimized box — so this mounts both, the same way, to prove the
    // round trip between them still works.
    render(
      <>
        <WindowLayer projectId="demo" />
        <MinimizedFilesTray />
      </>,
    )
    await screen.findByDisplayValue('hello')

    fireEvent.click(screen.getByRole('button', { name: 'Minimize' }))
    expect(useWindowStore.getState().windows['agents/a/soul.md'].minimized).toBe(true)

    // `getByRole` respects the hidden window's now-inaccessible title bar
    // (its `Minimize`/`Close` buttons), unlike a plain `getByText`/`getByTitle`
    // — so this uniquely finds the tray's own box.
    const box = screen.getByRole('button', { name: 'Restore soul.md' })

    fireEvent.click(box)
    expect(useWindowStore.getState().windows['agents/a/soul.md'].minimized).toBe(false)
  })

  it('asks before closing a dirty window, and Cancel keeps it open', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md')
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'edited' } })
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))

    expect(screen.getByText('Discard unsaved changes?')).toBeTruthy()
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeDefined()

    fireEvent.click(screen.getByText('Cancel'))
    expect(screen.queryByText('Discard unsaved changes?')).toBeNull()
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeDefined()
  })

  it('reports its dirty state to the window store, for the project switch to ask (I-3)', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md')
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')
    expect(useWindowStore.getState().windows['agents/a/soul.md'].dirty).toBe(false)

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'edited' } })
    expect(useWindowStore.getState().windows['agents/a/soul.md'].dirty).toBe(true)

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'hello' } })
    expect(useWindowStore.getState().windows['agents/a/soul.md'].dirty).toBe(false)
  })

  it('a save that lands after its window is gone touches neither the window nor the canvas', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    let resolveWrite: (value: MutationResponse) => void = () => {}
    vi.spyOn(api, 'writeFile').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveWrite = resolve
        }),
    )
    const errors = vi.spyOn(console, 'error')
    useWindowStore.getState().open('agents/a/soul.md')
    const { unmount } = render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'edited' } })
    fireEvent.click(screen.getByText('Save'))
    unmount()
    resolveWrite(emptyMutation)
    await new Promise((resolve) => setTimeout(resolve, 0))

    // The response describes a project the screen may have left: not adopted.
    expect(useCanvasStore.getState().projectId).toBeNull()
    expect(api.readFile).toHaveBeenCalledTimes(1)
    expect(errors).not.toHaveBeenCalled()
  })

  it('closes without asking when the draft is clean', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md')
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeUndefined()
  })

  it('a run folder file opens read-only, with no Save button', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(
      fileContent({ path: 'agents/a/runs/r1/report.md', text: 'the report' }),
    )
    useWindowStore.getState().open('agents/a/runs/r1/report.md')
    render(<FileWindow projectId="demo" path="agents/a/runs/r1/report.md" />)

    expect(await screen.findByDisplayValue('the report')).toBeTruthy()
    expect((screen.getByTestId('editor-textarea') as HTMLTextAreaElement).readOnly).toBe(true)
    expect(screen.queryByText('Save')).toBeNull()
  })

  it('a binary, non-image file says so instead of showing an editor', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(
      fileContent({ path: 'files/data.bin', text: null, binary: true }),
    )
    useWindowStore.getState().open('files/data.bin')
    render(<FileWindow projectId="demo" path="files/data.bin" />)

    expect(await screen.findByText('binary file — open in VS Code')).toBeTruthy()
    expect(screen.queryByTestId('editor-textarea')).toBeNull()
  })

  it('a raster image renders through the raw-file route', async () => {
    const blob = new Blob(['x'], { type: 'image/png' })
    vi.spyOn(api, 'readRaw').mockResolvedValue(blob)
    useWindowStore.getState().open('agents/a/runs/r1/pic.png')
    render(<FileWindow projectId="demo" path="agents/a/runs/r1/pic.png" />)

    const img = await screen.findByAltText('agents/a/runs/r1/pic.png')
    expect(img.getAttribute('src')).toBe('blob:mock-url')
  })

  it('a 413/415 on the image route shows an inline message, not a toast', async () => {
    vi.spyOn(api, 'readRaw').mockRejectedValue(
      new ApiError(415, 'unsupported_media_type', "'x.png' is not a supported image type"),
    )
    useWindowStore.getState().open('files/x.png')
    render(<FileWindow projectId="demo" path="files/x.png" />)

    expect(await screen.findByText("'x.png' is not a supported image type")).toBeTruthy()
  })

  it('save sends base_sha, the sha this window loaded', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValueOnce(fileContent()).mockResolvedValueOnce(
      fileContent({ text: 'edited' }),
    )
    const writeSpy = vi.spyOn(api, 'writeFile').mockResolvedValue(emptyMutation)
    useWindowStore.getState().open('agents/a/soul.md')
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'edited' } })
    fireEvent.click(screen.getByText('Save'))

    await vi.waitFor(() => expect(writeSpy).toHaveBeenCalledWith('demo', 'agents/a/soul.md', 'edited', 'sha-1'))
  })

  it('a 409 write_conflict shows the ConflictBar; Reload adopts the disk copy', async () => {
    vi.spyOn(api, 'readFile')
      .mockResolvedValueOnce(fileContent())
      .mockResolvedValueOnce(fileContent({ text: 'someone else wrote this', sha: 'sha-2' }))
    vi.spyOn(api, 'writeFile').mockRejectedValue(
      new ApiError(409, 'write_conflict', 'changed on disk', JSON.stringify({ path: 'agents/a/soul.md', current_sha: 'sha-2' })),
    )
    useWindowStore.getState().open('agents/a/soul.md')
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'my edit' } })
    fireEvent.click(screen.getByText('Save'))

    expect(await screen.findByText(/the save was refused/)).toBeTruthy()

    fireEvent.click(screen.getByText('Reload'))
    expect(await screen.findByDisplayValue('someone else wrote this')).toBeTruthy()
    expect(screen.queryByText(/the save was refused/)).toBeNull()
  })

  it('Overwrite sends the draft unconditionally, without base_sha', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValueOnce(fileContent()).mockResolvedValueOnce(
      fileContent({ text: 'my edit', sha: 'sha-3' }),
    )
    const writeSpy = vi
      .spyOn(api, 'writeFile')
      .mockRejectedValueOnce(
        new ApiError(409, 'write_conflict', 'changed on disk', JSON.stringify({ path: 'agents/a/soul.md', current_sha: 'sha-2' })),
      )
      .mockResolvedValueOnce(emptyMutation)
    useWindowStore.getState().open('agents/a/soul.md')
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'my edit' } })
    fireEvent.click(screen.getByText('Save'))
    await screen.findByText(/the save was refused/)

    fireEvent.click(screen.getByText('Overwrite'))

    await vi.waitFor(() => expect(writeSpy).toHaveBeenLastCalledWith('demo', 'agents/a/soul.md', 'my edit'))
    await vi.waitFor(() => expect(screen.queryByText(/the save was refused/)).toBeNull())
  })

  it('a file.changed for this path reloads silently while the draft is clean', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValueOnce(fileContent()).mockResolvedValueOnce(
      fileContent({ text: 'updated on disk' }),
    )
    useWindowStore.getState().open('agents/a/soul.md')
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    useCanvasStore.getState().applyEvent({
      type: 'file.changed',
      seq: 1,
      payload: { path: 'agents/a/soul.md' },
      author: { kind: 'disk_edit', id: 'watcher' },
    })

    expect(await screen.findByDisplayValue('updated on disk')).toBeTruthy()
    expect(screen.queryByText('This file changed on disk.')).toBeNull()
  })

  it('a file.changed for this path shows the ConflictBar proactively while dirty', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md')
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'my unsaved edit' } })
    useCanvasStore.getState().applyEvent({
      type: 'file.changed',
      seq: 1,
      payload: { path: 'agents/a/soul.md' },
      author: { kind: 'disk_edit', id: 'watcher' },
    })

    expect(await screen.findByText('This file changed on disk.')).toBeTruthy()
    // The dirty draft is left untouched.
    expect((screen.getByTestId('editor-textarea') as HTMLTextAreaElement).value).toBe('my unsaved edit')
  })

  // Fix round 1, Important 1: the backend broadcasts `file.changed` to every
  // subscriber — including the socket that made the write — from inside
  // `store.apply`, before the HTTP response for the save even returns. A
  // window must not read the echo of its own save as "changed on disk".
  it('ignores a file.changed echo of its own save while the save is still in flight', async () => {
    vi.spyOn(api, 'readFile')
      .mockResolvedValueOnce(fileContent())
      .mockResolvedValueOnce(fileContent({ text: 'edited', sha: 'sha-2' }))
    let resolveWrite: (value: MutationResponse) => void = () => {}
    vi.spyOn(api, 'writeFile').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveWrite = resolve
        }),
    )
    useWindowStore.getState().open('agents/a/soul.md')
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'edited' } })
    fireEvent.click(screen.getByText('Save'))

    // The write's own WS echo, arriving before its HTTP response — the draft
    // is still (briefly) dirty at this exact moment.
    useCanvasStore.getState().applyEvent({
      type: 'file.changed',
      seq: 1,
      payload: { path: 'agents/a/soul.md' },
      author: { kind: 'user', id: 'local' },
    })
    expect(screen.queryByText(/changed on disk/)).toBeNull()

    resolveWrite(emptyMutation)
    await vi.waitFor(() =>
      expect((screen.getByTestId('editor-textarea') as HTMLTextAreaElement).value).toBe('edited'),
    )
    // No conflict banner ever appeared, before or after the save resolved.
    expect(screen.queryByText(/changed on disk/)).toBeNull()
  })

  // Fix round 1, Important 1: `FileEditor`'s own `saving` state disables its
  // Save button, but the Ctrl+S shortcut has no such gate — two presses
  // before the first write resolves must still send exactly one.
  it('a fast double Ctrl+S sends exactly one write, not two', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    let resolveWrite: (value: MutationResponse) => void = () => {}
    const writeSpy = vi.spyOn(api, 'writeFile').mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveWrite = resolve
        }),
    )
    useWindowStore.getState().open('agents/a/soul.md')
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    const textarea = screen.getByTestId('editor-textarea')
    fireEvent.change(textarea, { target: { value: 'edited' } })
    fireEvent.keyDown(textarea, { key: 's', ctrlKey: true })
    fireEvent.keyDown(textarea, { key: 's', ctrlKey: true })

    expect(writeSpy).toHaveBeenCalledTimes(1)

    resolveWrite(emptyMutation)
    await vi.waitFor(() => expect(writeSpy).toHaveBeenCalledTimes(1))
  })
})

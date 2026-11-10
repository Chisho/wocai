import { readFileSync } from 'node:fs'
import path from 'node:path'

import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { HistoryEntryView } from '../api/historyTypes'
import type { FileContent, MutationResponse, SavedCopy } from '../api/types'
import { useFilesStore } from '../files/filesStore'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useHistoryStore } from '../store/historyStore'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'
import { useWindowStore } from '../store/windowStore'
import { FileEditor } from './FileEditor'
import { FileWindow } from './FileWindow'
import { MinimizedFilesTray } from './MinimizedFilesTray'
import { openArea } from './placement'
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
  project: { id: 'demo', canvas: { nodes: [], edges: [] }, not_on_canvas: [], not_on_canvas_hidden: 0, agents_not_on_canvas: [], agents_not_on_canvas_hidden: 0, not_declared: [], not_declared_hidden: 0 },
  edge_id: null, renamed: {},
  node_id: null,
}

function fileContent(overrides: Partial<FileContent> = {}): FileContent {
  return { path: 'agents/a/soul.md', text: 'hello', binary: false, sha: 'sha-1', ...overrides }
}

// The tests above the Markdown block read and edit the raw text, so their
// `.md` files start in the raw view; a `.md` file opens rendered by default.
const RAW_PATHS = ['agents/a/soul.md', 'a.md', 'b.md', 'agents/a/runs/r1/report.md']

beforeEach(() => {
  useWindowStore.getState().reset()
  useCanvasStore.getState().reset()
  useHistoryStore.getState().resetHistory()
  for (const path of RAW_PATHS) useWindowStore.getState().setMarkdownView(path, 'raw')
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FileWindow', () => {
  it('loads and shows the file once opened', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md', openArea())

    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)

    // The title names the file, its folder beside it, the full path as the
    // tooltip — and only there: the editor below no longer repeats it.
    expect(screen.getByText('soul.md')).toBeTruthy()
    expect(screen.getByText('agents/a')).toBeTruthy()
    expect(screen.getByTitle('agents/a/soul.md')).toBeTruthy()
    expect(await screen.findByDisplayValue('hello')).toBeTruthy()
    expect(screen.queryByText('agents/a/soul.md')).toBeNull()
  })

  it('maximizes and restores from its button and from a double-click on the title bar', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    const { container } = render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')
    const before = useWindowStore.getState().windows['agents/a/soul.md']

    fireEvent.click(screen.getByRole('button', { name: 'Maximize' }))
    expect(useWindowStore.getState().windows['agents/a/soul.md'].restoreTo).not.toBeNull()
    expect(container.querySelector('.file-window-maximized')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Restore size' }))
    const restored = useWindowStore.getState().windows['agents/a/soul.md']
    expect(restored.restoreTo).toBeNull()
    expect(restored.position).toEqual(before.position)
    expect(restored.size).toEqual(before.size)

    fireEvent.doubleClick(container.querySelector('.file-window-title') as HTMLElement)
    expect(useWindowStore.getState().windows['agents/a/soul.md'].restoreTo).not.toBeNull()
    // A double-click on one of the title bar's buttons is that button's own.
    fireEvent.doubleClick(screen.getByRole('button', { name: 'Minimize' }))
    expect(useWindowStore.getState().windows['agents/a/soul.md'].restoreTo).not.toBeNull()
  })

  it('marks only the window on top as focused', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().open('b.md', openArea())
    render(
      <>
        <FileWindow projectId="demo" path="a.md" />
        <FileWindow projectId="demo" path="b.md" />
      </>,
    )
    const a = screen.getByTestId('file-window-a.md')
    const b = screen.getByTestId('file-window-b.md')
    expect(b.classList.contains('file-window-focused')).toBe(true)
    expect(a.classList.contains('file-window-focused')).toBe(false)

    fireEvent.mouseDown(a)
    expect(a.classList.contains('file-window-focused')).toBe(true)
    expect(b.classList.contains('file-window-focused')).toBe(false)
  })

  it('Escape closes a clean window', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    fireEvent.keyDown(screen.getByTestId('editor-textarea'), { key: 'Escape' })
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeUndefined()
  })

  it('Escape never closes a dirty window: it asks, and a second Escape cancels the question', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    const editor = screen.getByTestId('editor-textarea')
    fireEvent.change(editor, { target: { value: 'edited' } })
    fireEvent.keyDown(editor, { key: 'Escape' })
    expect(screen.getByText('Discard unsaved changes?')).toBeTruthy()
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeDefined()

    fireEvent.keyDown(editor, { key: 'Escape' })
    expect(screen.queryByText('Discard unsaved changes?')).toBeNull()
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeDefined()
    expect(screen.getByDisplayValue('edited')).toBeTruthy()
  })

  it('moves focus into the discard question when it opens, and back to the editor when it is cancelled', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    const editor = await screen.findByDisplayValue('hello')

    editor.focus()
    fireEvent.change(editor, { target: { value: 'edited' } })
    fireEvent.keyDown(editor, { key: 'Escape' })
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Cancel' }))

    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    expect(screen.queryByText('Discard unsaved changes?')).toBeNull()
    expect(document.activeElement).toBe(editor)

    // The same through the Cancel button itself.
    fireEvent.keyDown(editor, { key: 'Escape' })
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(document.activeElement).toBe(editor)
  })

  it('hands focus to the window underneath when a clean window closes, and to the canvas after the last', async () => {
    vi.spyOn(api, 'readFile').mockImplementation(async (_project, path) => fileContent({ path, text: path }))
    useWindowStore.getState().open('a.md', openArea())
    useWindowStore.getState().open('b.md', openArea())
    render(
      <>
        <main data-testid="canvas" tabIndex={-1} />
        <FileWindow projectId="demo" path="a.md" />
        <FileWindow projectId="demo" path="b.md" />
      </>,
    )
    const a = await screen.findByDisplayValue('a.md')
    const b = await screen.findByDisplayValue('b.md')

    b.focus()
    fireEvent.keyDown(b, { key: 'Escape' })
    expect(useWindowStore.getState().windows['b.md']).toBeUndefined()
    expect(document.activeElement).toBe(a)

    fireEvent.keyDown(a, { key: 'Escape' })
    expect(document.activeElement).toBe(screen.getByTestId('canvas'))
  })

  it('leaves an Escape the editor already handled alone', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    const editor = await screen.findByDisplayValue('hello')

    editor.addEventListener('keydown', (event) => event.preventDefault())
    fireEvent.keyDown(editor, { key: 'Escape' })
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeDefined()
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
    useWindowStore.getState().open('agents/a/soul.md', openArea())

    const { container } = render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    const rndRoot = container.querySelector('.file-window') as HTMLElement
    expect(rndRoot).toBeTruthy()
    expect(rndRoot.style.display).toBe('flex')
    expect(rndRoot.style.flexDirection).toBe('column')
  })

  // Regression (Phase 7): react-rnd places the window with its own inline
  // `transform` and measures its offset from the parent at mount. An entry
  // animation that also sets `transform` replaced that translate for the
  // first frame, so the measure was wrong and every window drew at twice its
  // stored position. jsdom has no layout, so this checks the stylesheet.
  it("the window's entry animation never sets a transform", () => {
    const css = readFileSync(path.resolve(process.cwd(), 'src/app.css'), 'utf8')
    const name = /\.file-window\s*\{[^}]*animation:\s*([\w-]+)/.exec(css)?.[1]
    expect(name).toBeDefined()
    const keyframes = new RegExp(`@keyframes ${name}\\s*\\{([\\s\\S]*?)\\n\\}`).exec(css)?.[1]
    expect(keyframes).toBeDefined()
    expect(keyframes).not.toMatch(/transform|translate/)
  })

  it('renders nothing for a path with no open window', () => {
    const { container } = render(<FileWindow projectId="demo" path="nope.md" />)
    expect(container.firstChild).toBeNull()
  })

  it('minimizing hides the window and shows a box in the canvas tray; the box restores it', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md', openArea())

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
    useWindowStore.getState().open('agents/a/soul.md', openArea())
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
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')
    expect(useWindowStore.getState().windows['agents/a/soul.md'].dirty).toBe(false)

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'edited' } })
    expect(useWindowStore.getState().windows['agents/a/soul.md'].dirty).toBe(true)

    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'hello' } })
    expect(useWindowStore.getState().windows['agents/a/soul.md'].dirty).toBe(false)
  })

  // Regression (Phase 7, the flaky unit test): the "clean" notice for a
  // freshly shown text must be out by the time that text is on screen. It
  // used to come from a passive effect, which could still be pending when
  // the first keystroke arrived and then marked the window clean again —
  // the two dirty-state tests above failed that way under CPU load. Here the
  // render runs outside `act`, so a passive effect would be left to a later
  // task; the first DOM mutation (a microtask) must already see the notice.
  it('tells the window the new text is clean in the same commit that shows it', async () => {
    const flag = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
    const previous = flag.IS_REACT_ACT_ENVIRONMENT
    flag.IS_REACT_ACT_ENVIRONMENT = false
    const container = document.createElement('div')
    document.body.append(container)
    const root = createRoot(container)
    try {
      const onDraftChange = vi.fn()
      const shown = new Promise<void>((resolve) => {
        const observer = new MutationObserver(() => {
          observer.disconnect()
          resolve()
        })
        observer.observe(container, { childList: true, subtree: true })
      })
      root.render(<FileEditor path="notes.md" initial="hello" onSave={async () => {}} onDraftChange={onDraftChange} />)
      await shown
      expect(onDraftChange).toHaveBeenCalledWith('hello', false)
    } finally {
      root.unmount()
      container.remove()
      flag.IS_REACT_ACT_ENVIRONMENT = previous
    }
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
    useWindowStore.getState().open('agents/a/soul.md', openArea())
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
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')

    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeUndefined()
  })

  it('a run folder file opens read-only, with no Save button', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(
      fileContent({ path: 'agents/a/runs/r1/report.md', text: 'the report' }),
    )
    useWindowStore.getState().open('agents/a/runs/r1/report.md', openArea())
    render(<FileWindow projectId="demo" path="agents/a/runs/r1/report.md" />)

    expect(await screen.findByDisplayValue('the report')).toBeTruthy()
    expect((screen.getByTestId('editor-textarea') as HTMLTextAreaElement).readOnly).toBe(true)
    expect(screen.queryByText('Save')).toBeNull()
  })

  describe('Run on a script (mode off only)', () => {
    const runtime = (sandbox: boolean) => ({ projects_root: 'C:\\Wocai\\projects', sandbox, copilot_version: null })
    beforeEach(() => useAppStore.setState({ runtime: runtime(false) }))
    afterEach(() => useAppStore.setState({ runtime: null }))

    it('a .py file of an agent has a Run button that opens the Run dialog; other files have none', async () => {
      useShellStore.setState({ runScript: null })
      vi.spyOn(api, 'readFile').mockImplementation(async (_p, path) => fileContent({ path, text: 'print(1)' }))
      useWindowStore.getState().open('agents/a/workspace/tool.py', openArea())
      render(<FileWindow projectId="demo" path="agents/a/workspace/tool.py" />)
      await screen.findByDisplayValue('print(1)')
      fireEvent.click(screen.getByRole('button', { name: 'Run' }))
      expect(useShellStore.getState().runScript).toEqual({ agent: 'a', path: 'agents/a/workspace/tool.py' })
      cleanup()

      useWindowStore.getState().open('files/tool.py', openArea())
      render(<FileWindow projectId="demo" path="files/tool.py" />)
      await screen.findByDisplayValue('print(1)')
      expect(screen.queryByRole('button', { name: 'Run' })).toBeNull()
    })

    it('Run is disabled while the window holds unsaved text', async () => {
      vi.spyOn(api, 'readFile').mockImplementation(async (_p, path) => fileContent({ path, text: 'print(1)' }))
      useWindowStore.getState().open('agents/a/workspace/tool.py', openArea())
      render(<FileWindow projectId="demo" path="agents/a/workspace/tool.py" />)
      await screen.findByDisplayValue('print(1)')
      fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'print(2)' } })
      const run = screen.getByRole('button', { name: 'Run' }) as HTMLButtonElement
      expect(run.disabled).toBe(true)
      expect(run.title).toBe('Save the file first')
      fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'print(1)' } })
      expect((screen.getByRole('button', { name: 'Run' }) as HTMLButtonElement).disabled).toBe(false)
    })

    it('in sandbox mode, and while the runtime loads, a .py file of an agent has no Run button', async () => {
      vi.spyOn(api, 'readFile').mockImplementation(async (_p, path) => fileContent({ path, text: 'print(1)' }))
      useWindowStore.getState().open('agents/a/workspace/tool.py', openArea())
      useAppStore.setState({ runtime: runtime(true) })
      render(<FileWindow projectId="demo" path="agents/a/workspace/tool.py" />)
      await screen.findByDisplayValue('print(1)')
      expect(screen.queryByRole('button', { name: 'Run' })).toBeNull()
      cleanup()

      useAppStore.setState({ runtime: null })
      render(<FileWindow projectId="demo" path="agents/a/workspace/tool.py" />)
      await screen.findByDisplayValue('print(1)')
      expect(screen.queryByRole('button', { name: 'Run' })).toBeNull()
    })
  })

  describe('Save a copy', () => {
    const SAVE_TITLE = 'Save a copy of this file in files/, with the date and time in its name'
    const savedCopy = (path: string): SavedCopy => ({ ...emptyMutation, path })

    it('shows Save a copy in each file window, also for a run file and a binary file', async () => {
      const paths = ['agents/a/soul.md', 'agents/a/runs/r1/report.md', 'files/data.bin', 'agents/a/runs/r1/pic.png']
      vi.spyOn(api, 'readRaw').mockResolvedValue(new Blob(['x'], { type: 'image/png' }))
      vi.spyOn(api, 'readFile').mockImplementation(async (_p, path) =>
        path === 'files/data.bin' ? fileContent({ path, text: null, binary: true }) : fileContent({ path }),
      )
      for (const path of paths) {
        useWindowStore.getState().open(path, openArea())
        render(<FileWindow projectId="demo" path={path} />)
        const button = screen.getByRole('button', { name: 'Save a copy' }) as HTMLButtonElement
        expect(button.title).toBe(SAVE_TITLE)
        expect(button.disabled).toBe(false)
        cleanup()
      }
    })

    it('disables Save a copy while the window has unsaved text, with the reason', async () => {
      vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
      useWindowStore.getState().open('agents/a/soul.md', openArea())
      render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
      await screen.findByDisplayValue('hello')
      fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'changed' } })
      const button = screen.getByRole('button', { name: 'Save a copy' }) as HTMLButtonElement
      expect(button.disabled).toBe(true)
      expect(button.title).toBe('Save your changes first. A copy takes the file as it is on disk.')
      fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: 'hello' } })
      expect((screen.getByRole('button', { name: 'Save a copy' }) as HTMLButtonElement).disabled).toBe(false)
    })

    it('sends the path and the local stamp, and shows the success toast with the path', async () => {
      vi.useFakeTimers({ toFake: ['Date'] })
      vi.setSystemTime(new Date(2026, 9, 25, 14, 32))
      try {
        vi.spyOn(api, 'readFile').mockResolvedValue(fileContent({ path: 'files/notes.txt', text: 'hello' }))
        const saveCopy = vi
          .spyOn(api, 'saveCopy')
          .mockResolvedValue(savedCopy('files/notes-2026-10-25-1432.txt'))
        useToastStore.setState({ toasts: [] })
        useWindowStore.getState().open('files/notes.txt', openArea())
        render(<FileWindow projectId="demo" path="files/notes.txt" />)
        await screen.findByDisplayValue('hello')
        await act(async () => {
          fireEvent.click(screen.getByRole('button', { name: 'Save a copy' }))
        })
        expect(saveCopy).toHaveBeenCalledWith('demo', 'files/notes.txt', '2026-10-25-1432')
        expect(useToastStore.getState().toasts.map((t) => t.message)).toEqual([
          'Saved a copy as files/notes-2026-10-25-1432.txt.',
        ])
        // The window stays on its file.
        expect(useWindowStore.getState().windows['files/notes.txt']).toBeDefined()
      } finally {
        vi.useRealTimers()
      }
    })

    it('sends one request at a time, and disables the button while it runs', async () => {
      vi.spyOn(api, 'readFile').mockResolvedValue(fileContent({ path: 'files/notes.txt', text: 'hello' }))
      let finish: (value: SavedCopy) => void = () => {}
      const saveCopy = vi.spyOn(api, 'saveCopy').mockReturnValue(new Promise((resolve) => (finish = resolve)))
      useWindowStore.getState().open('files/notes.txt', openArea())
      render(<FileWindow projectId="demo" path="files/notes.txt" />)
      await screen.findByDisplayValue('hello')
      const button = screen.getByRole('button', { name: 'Save a copy' }) as HTMLButtonElement
      fireEvent.click(button)
      fireEvent.click(button)
      expect(saveCopy).toHaveBeenCalledTimes(1)
      expect(button.disabled).toBe(true)
      await act(async () => finish(savedCopy('files/notes-2026-10-25-1432.txt')))
      expect(button.disabled).toBe(false)
    })

    it('feeds the answer project to the canvas store when the window is still open', async () => {
      const replaceFromServer = vi.fn()
      useCanvasStore.setState({ replaceFromServer })
      vi.spyOn(api, 'readFile').mockResolvedValue(fileContent({ path: 'files/notes.txt', text: 'hello' }))
      const res = savedCopy('files/notes-2026-10-25-1432.txt')
      vi.spyOn(api, 'saveCopy').mockResolvedValue(res)
      useWindowStore.getState().open('files/notes.txt', openArea())
      render(<FileWindow projectId="demo" path="files/notes.txt" />)
      await screen.findByDisplayValue('hello')
      await act(async () => {
        fireEvent.click(screen.getByRole('button', { name: 'Save a copy' }))
      })
      expect(replaceFromServer).toHaveBeenCalledTimes(1)
      expect(replaceFromServer).toHaveBeenCalledWith(res.project)
    })

    it('skips the canvas store but still toasts when the window closes before the answer', async () => {
      const replaceFromServer = vi.fn()
      useCanvasStore.setState({ replaceFromServer })
      useToastStore.setState({ toasts: [] })
      vi.spyOn(api, 'readFile').mockResolvedValue(fileContent({ path: 'files/notes.txt', text: 'hello' }))
      let finish: (value: SavedCopy) => void = () => {}
      vi.spyOn(api, 'saveCopy').mockReturnValue(new Promise((resolve) => (finish = resolve)))
      useWindowStore.getState().open('files/notes.txt', openArea())
      const { unmount } = render(<FileWindow projectId="demo" path="files/notes.txt" />)
      await screen.findByDisplayValue('hello')
      fireEvent.click(screen.getByRole('button', { name: 'Save a copy' }))
      unmount()
      await act(async () => finish(savedCopy('files/notes-2026-10-25-1432.txt')))
      expect(replaceFromServer).not.toHaveBeenCalled()
      expect(useToastStore.getState().toasts.map((t) => t.message)).toEqual([
        'Saved a copy as files/notes-2026-10-25-1432.txt.',
      ])
    })

    it('shows the server refusal as an error toast and is enabled again after it', async () => {
      vi.spyOn(api, 'readFile').mockResolvedValue(fileContent({ path: 'files/notes.txt', text: 'hello' }))
      vi.spyOn(api, 'saveCopy').mockRejectedValue(
        new ApiError(413, 'file_too_large', 'files/notes.txt is 120 MB. A copy can be at most 100 MiB. Copy it in VS Code.'),
      )
      useToastStore.setState({ toasts: [] })
      useWindowStore.getState().open('files/notes.txt', openArea())
      render(<FileWindow projectId="demo" path="files/notes.txt" />)
      await screen.findByDisplayValue('hello')
      fireEvent.click(screen.getByRole('button', { name: 'Save a copy' }))
      await vi.waitFor(() => expect(useToastStore.getState().toasts).toHaveLength(1))
      expect(useToastStore.getState().toasts[0]).toMatchObject({
        kind: 'error',
        message: 'files/notes.txt is 120 MB. A copy can be at most 100 MiB. Copy it in VS Code.',
      })
      await vi.waitFor(() =>
        expect((screen.getByRole('button', { name: 'Save a copy' }) as HTMLButtonElement).disabled).toBe(false),
      )
    })
  })

  it('a binary, non-image file says so instead of showing an editor', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(
      fileContent({ path: 'files/data.bin', text: null, binary: true }),
    )
    useWindowStore.getState().open('files/data.bin', openArea())
    render(<FileWindow projectId="demo" path="files/data.bin" />)

    expect(await screen.findByText('binary file — open in VS Code')).toBeTruthy()
    expect(screen.queryByTestId('editor-textarea')).toBeNull()
  })

  it('a raster image renders through the raw-file route', async () => {
    const blob = new Blob(['x'], { type: 'image/png' })
    vi.spyOn(api, 'readRaw').mockResolvedValue(blob)
    useWindowStore.getState().open('agents/a/runs/r1/pic.png', openArea())
    render(<FileWindow projectId="demo" path="agents/a/runs/r1/pic.png" />)

    const readFile = vi.spyOn(api, 'readFile')
    const img = await screen.findByAltText('agents/a/runs/r1/pic.png')
    expect(img.getAttribute('src')).toBe('blob:mock-url')
    // An image is never read as text (nor toasted about when that fails).
    expect(readFile).not.toHaveBeenCalled()
  })

  it('a 413/415 on the image route shows an inline message, not a toast', async () => {
    vi.spyOn(api, 'readRaw').mockRejectedValue(
      new ApiError(415, 'unsupported_media_type', "'x.png' is not a supported image type"),
    )
    useWindowStore.getState().open('files/x.png', openArea())
    render(<FileWindow projectId="demo" path="files/x.png" />)

    expect(await screen.findByText("'x.png' is not a supported image type")).toBeTruthy()
  })

  it('save sends base_sha, the sha this window loaded', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValueOnce(fileContent()).mockResolvedValueOnce(
      fileContent({ text: 'edited' }),
    )
    const writeSpy = vi.spyOn(api, 'writeFile').mockResolvedValue(emptyMutation)
    useWindowStore.getState().open('agents/a/soul.md', openArea())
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
    useWindowStore.getState().open('agents/a/soul.md', openArea())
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
    useWindowStore.getState().open('agents/a/soul.md', openArea())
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
    useWindowStore.getState().open('agents/a/soul.md', openArea())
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
    useWindowStore.getState().open('agents/a/soul.md', openArea())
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
    useWindowStore.getState().open('agents/a/soul.md', openArea())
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
    useWindowStore.getState().open('agents/a/soul.md', openArea())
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

describe('FileWindow, a Markdown file (MarkdownViewer.md)', () => {
  const RULES = 'agents/a/workflow/10-extract/rules.md'
  const TOGGLE = { name: 'Show raw Markdown' }

  function openRules(text = '# Extract\n\nRead the **input**.') {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent({ path: RULES, text }))
    useWindowStore.getState().open(RULES, openArea())
    return render(<FileWindow projectId="demo" path={RULES} />)
  }

  // The R19 ruling: Ctrl+E is the toggle key, and a Markdown window that is
  // active catches it at the document.
  it('opens rendered, with a meta line, and the raw editor hidden', async () => {
    openRules()
    expect(await screen.findByRole('heading', { level: 1, name: 'Extract' })).toBeTruthy()
    expect(screen.getByTestId('markdown-view').textContent).toContain('30 bytes')
    expect(screen.getByTestId('editor-textarea').closest('[hidden]')).not.toBeNull()
    expect(screen.getByRole('button', TOGGLE).getAttribute('aria-pressed')).toBe('false')
    expect(screen.getByRole('button', TOGGLE).getAttribute('title')).toBe('Show raw Markdown (Ctrl+E)')
  })

  it('the toggle shows the raw editor and keeps the choice for this file; Ctrl+E switches back', async () => {
    openRules()
    await screen.findByRole('heading', { level: 1, name: 'Extract' })
    fireEvent.click(screen.getByRole('button', TOGGLE))
    expect(screen.getByRole('button', TOGGLE).getAttribute('aria-pressed')).toBe('true')
    expect(screen.getByRole('button', TOGGLE).getAttribute('title')).toBe('Show rendered (Ctrl+E)')
    expect(screen.getByTestId('editor-textarea').closest('[hidden]')).toBeNull()
    expect(useWindowStore.getState().markdownView[RULES]).toBe('raw')

    fireEvent.keyDown(screen.getByTestId('editor-textarea'), { key: 'e', code: 'KeyE', ctrlKey: true })
    expect(useWindowStore.getState().markdownView[RULES]).toBe('rendered')
    expect(screen.getByRole('heading', { level: 1, name: 'Extract' })).toBeTruthy()
  })

  describe('the toggle key at the document (R19 probe)', () => {
    const OTHER = 'agents/a/workflow/20-check/rules.md'
    const CTRL_E = { key: 'e', code: 'KeyE', ctrlKey: true }

    // A Markdown window takes focus (and so the top place) when its content
    // loads, so the test waits for both and then puts `topPath` on top.
    async function openBoth(topPath: string) {
      vi.spyOn(api, 'readFile').mockImplementation((_project, path) =>
        Promise.resolve(fileContent({ path, text: path.endsWith('.md') ? `# ${path}` : 'print(1)' })),
      )
      useWindowStore.getState().open(OTHER, openArea())
      useWindowStore.getState().open(topPath, openArea())
      render(
        <>
          <FileWindow projectId="demo" path={OTHER} />
          <FileWindow projectId="demo" path={topPath} />
        </>,
      )
      await screen.findByRole('heading', { level: 1, name: OTHER })
      await screen.findByTestId(`file-window-${topPath}`)
      await vi.waitFor(() => expect(api.readFile).toHaveBeenCalledTimes(2))
      act(() => useWindowStore.getState().focus(topPath))
      ;(document.activeElement as HTMLElement | null)?.blur()
    }

    it('with the focus on the page body, toggles the active Markdown window and takes the key', async () => {
      openRules()
      await screen.findByRole('heading', { level: 1, name: 'Extract' })
      ;(document.activeElement as HTMLElement | null)?.blur()
      expect(document.activeElement).toBe(document.body)
      const notPrevented = fireEvent.keyDown(document.body, CTRL_E)
      expect(notPrevented).toBe(false)
      expect(useWindowStore.getState().markdownView[RULES]).toBe('raw')
    })

    it('with two Markdown windows, only the active one toggles', async () => {
      await openBoth(RULES)
      fireEvent.keyDown(document.body, CTRL_E)
      expect(useWindowStore.getState().markdownView[RULES]).toBe('raw')
      expect(useWindowStore.getState().markdownView[OTHER]).toBeUndefined()
    })

    it('with a window that is not Markdown active, does nothing and leaves the key', async () => {
      const SCRIPT = 'agents/a/workspace/run.py'
      await openBoth(SCRIPT)
      const before = useWindowStore.getState().markdownView
      const notPrevented = fireEvent.keyDown(document.body, CTRL_E)
      expect(notPrevented).toBe(true)
      expect(useWindowStore.getState().markdownView).toBe(before)
    })

    it('with the window minimized, does nothing and leaves the key', async () => {
      openRules()
      await screen.findByRole('heading', { level: 1, name: 'Extract' })
      act(() => useWindowStore.getState().minimize(RULES))
      const notPrevented = fireEvent.keyDown(document.body, CTRL_E)
      expect(notPrevented).toBe(true)
      expect(useWindowStore.getState().markdownView[RULES]).toBeUndefined()
    })

    it('with a modal dialog open and focused, does nothing and leaves the key', async () => {
      openRules()
      await screen.findByRole('heading', { level: 1, name: 'Extract' })
      render(
        <div role="dialog" aria-modal="true" aria-label="Question">
          <button type="button">Answer</button>
        </div>,
      )
      screen.getByRole('button', { name: 'Answer' }).focus()
      const notPrevented = fireEvent.keyDown(document.activeElement as HTMLElement, CTRL_E)
      expect(notPrevented).toBe(true)
      expect(useWindowStore.getState().markdownView[RULES]).toBeUndefined()
    })

    it('after its window closes, does nothing and leaves the key', async () => {
      openRules()
      await screen.findByRole('heading', { level: 1, name: 'Extract' })
      act(() => useWindowStore.getState().close(RULES))
      const notPrevented = fireEvent.keyDown(document.body, CTRL_E)
      expect(notPrevented).toBe(true)
      expect(useWindowStore.getState().markdownView[RULES]).toBeUndefined()
    })

    it('leaves the key to an editor that used it already', async () => {
      openRules()
      await screen.findByRole('heading', { level: 1, name: 'Extract' })
      const handled = (event: Event) => event.preventDefault()
      document.body.addEventListener('keydown', handled)
      try {
        fireEvent.keyDown(document.body, CTRL_E)
      } finally {
        document.body.removeEventListener('keydown', handled)
      }
      expect(useWindowStore.getState().markdownView[RULES]).toBeUndefined()
    })
  })

  it('the rendered view shows the raw edits that are not saved yet', async () => {
    openRules()
    await screen.findByRole('heading', { level: 1, name: 'Extract' })
    fireEvent.click(screen.getByRole('button', TOGGLE))
    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: '# Changed' } })
    fireEvent.click(screen.getByRole('button', TOGGLE))
    expect(screen.getByRole('heading', { level: 1, name: 'Changed' })).toBeTruthy()
    expect(useWindowStore.getState().windows[RULES].dirty).toBe(true)
  })

  it('raw edit, toggle to rendered and back, save: the write carries the sha this window loaded', async () => {
    const writeSpy = vi.spyOn(api, 'writeFile').mockResolvedValue(emptyMutation)
    openRules()
    // A read on a toggle would get another sha; the save must not use it.
    vi.mocked(api.readFile).mockResolvedValue(fileContent({ path: RULES, text: 'disk', sha: 'sha-2' }))
    await screen.findByRole('heading', { level: 1, name: 'Extract' })
    expect(api.readFile).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', TOGGLE))
    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: '# Changed' } })
    fireEvent.click(screen.getByRole('button', TOGGLE))
    expect(screen.getByRole('heading', { level: 1, name: 'Changed' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', TOGGLE))
    fireEvent.click(screen.getByText('Save'))
    await vi.waitFor(() => expect(writeSpy).toHaveBeenCalledWith('demo', RULES, '# Changed', 'sha-1'))
    expect(api.readFile).toHaveBeenCalledTimes(2) // the first read, and the one after the save
  })

  it('a change on disk that comes while the rendered view shows a dirty draft still guards the save', async () => {
    const writeSpy = vi
      .spyOn(api, 'writeFile')
      .mockRejectedValue(new ApiError(409, 'write_conflict', 'changed on disk', JSON.stringify({ path: RULES, current_sha: 'sha-2' })))
    openRules()
    await screen.findByRole('heading', { level: 1, name: 'Extract' })
    fireEvent.click(screen.getByRole('button', TOGGLE))
    fireEvent.change(screen.getByTestId('editor-textarea'), { target: { value: '# Mine' } })
    fireEvent.click(screen.getByRole('button', TOGGLE))
    act(() => {
      useCanvasStore.getState().applyEvent({
        type: 'file.changed',
        seq: 1,
        payload: { path: RULES },
        author: { kind: 'disk_edit', id: 'watcher' },
      })
    })
    // The draft stays; the rendered view still shows it.
    expect(screen.getByRole('heading', { level: 1, name: 'Mine' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', TOGGLE))
    expect(await screen.findByText('This file changed on disk.')).toBeTruthy()

    // The save still sends the loaded sha, so that the server refuses it.
    fireEvent.click(screen.getByText('Save'))
    await vi.waitFor(() => expect(writeSpy).toHaveBeenCalledWith('demo', RULES, '# Mine', 'sha-1'))
    expect(await screen.findByText(/the save was refused/)).toBeTruthy()
  })

  it('a run file is a record: read-only in both views', async () => {
    const report = 'agents/a/runs/r1/summary.md'
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent({ path: report, text: '# Done' }))
    useWindowStore.getState().open(report, openArea())
    render(<FileWindow projectId="demo" path={report} />)
    await screen.findByRole('heading', { level: 1, name: 'Done' })
    expect(screen.getByTestId('markdown-view').textContent).toContain('A run')
    expect(screen.getByTestId('markdown-view').textContent).toContain('Read-only')
    fireEvent.click(screen.getByRole('button', TOGGLE))
    expect((screen.getByTestId('editor-textarea') as HTMLTextAreaElement).readOnly).toBe(true)
    expect(screen.queryByRole('button', { name: 'Save' })).toBeNull()
  })

  describe('a link to a project path', () => {
    const CHECK = 'agents/a/workflow/20-check/check.py'

    function openWithLink(target: string, gate: Promise<void> = Promise.resolve()) {
      vi.spyOn(api, 'readFile').mockImplementation(async (_project, path) => {
        if (path !== RULES) await gate
        return fileContent({ path, text: path === RULES ? `Then [the link](${target}).` : 'print(1)' })
      })
      useWindowStore.getState().open(RULES, openArea())
      render(<WindowLayer projectId="demo" />)
    }

    it('a file opens in a window that takes the focus, into its pane once loaded, so the first Escape closes it', async () => {
      vi.spyOn(api, 'listFolder').mockRejectedValue(new ApiError(404, 'not_found', 'not a folder'))
      let open: () => void = () => {}
      openWithLink('../20-check/check.py', new Promise<void>((resolve) => (open = resolve)))
      fireEvent.click(await screen.findByRole('button', { name: 'the link' }))
      await vi.waitFor(() => expect(useWindowStore.getState().windows[CHECK]).toBeDefined())
      const created = await screen.findByTestId(`file-window-${CHECK}`)
      // The text is not there yet: the window itself holds the focus.
      await vi.waitFor(() => expect(document.activeElement).toBe(created))
      open()
      // The pane takes the focus when the text is there, not only the window.
      const editor = await within(created).findByTestId('editor-textarea')
      await vi.waitFor(() => expect(document.activeElement).toBe(editor))
      fireEvent.keyDown(document.activeElement as HTMLElement, { key: 'Escape' })
      expect(useWindowStore.getState().windows[CHECK]).toBeUndefined()
      expect(useWindowStore.getState().windows[RULES]).toBeDefined()
    })

    it('a 400 (a folder outside the three scopes) is a file link: its window shows the error', async () => {
      vi.spyOn(api, 'listFolder').mockRejectedValue(new ApiError(400, 'invalid_path', 'not in a scope'))
      openWithLink('../20-check/check.py')
      fireEvent.click(await screen.findByRole('button', { name: 'the link' }))
      await vi.waitFor(() => expect(useWindowStore.getState().windows[CHECK]).toBeDefined())
    })

    it('a failure that says nothing about the target (5xx, network) shows a toast and opens nothing', async () => {
      vi.spyOn(api, 'listFolder').mockRejectedValue(new ApiError(503, 'unavailable', 'the server is busy'))
      useToastStore.setState({ toasts: [] })
      openWithLink('../20-check/check.py')
      fireEvent.click(await screen.findByRole('button', { name: 'the link' }))
      await vi.waitFor(() => expect(useToastStore.getState().toasts).toHaveLength(1))
      expect(Object.keys(useWindowStore.getState().windows)).toEqual([RULES])
    })

    it('a project that is not there (404 project_not_found) is not a file link: a toast, and nothing opens', async () => {
      vi.spyOn(api, 'listFolder').mockRejectedValue(new ApiError(404, 'project_not_found', "No project named 'demo'"))
      useToastStore.setState({ toasts: [] })
      openWithLink('../20-check/check.py')
      fireEvent.click(await screen.findByRole('button', { name: 'the link' }))
      await vi.waitFor(() => expect(useToastStore.getState().toasts).toHaveLength(1))
      expect(useToastStore.getState().toasts[0]?.message).toBe("No project named 'demo'")
      expect(Object.keys(useWindowStore.getState().windows)).toEqual([RULES])
    })

    it('an answer that comes after a project switch is dropped', async () => {
      let answer: () => void = () => {}
      vi.spyOn(api, 'listFolder').mockReturnValue(new Promise((_resolve, reject) => (answer = () => reject(new ApiError(404, 'not_found', 'x')))))
      openWithLink('../20-check/check.py')
      fireEvent.click(await screen.findByRole('button', { name: 'the link' }))
      useCanvasStore.setState({ projectId: 'other' })
      answer()
      await new Promise((resolve) => setTimeout(resolve, 20))
      expect(Object.keys(useWindowStore.getState().windows)).toEqual([RULES])
    })

    it('a folder opens in the Files panel, shows the panel, and opens no window', async () => {
      vi.spyOn(api, 'listFolder').mockResolvedValue({ path: 'agents/a/runs', entries: [], hidden: 0, truncated: false })
      const openPanel = vi.fn()
      useShellStore.setState({ opener: openPanel })
      openWithLink('/agents/a/runs/')
      fireEvent.click(await screen.findByRole('button', { name: 'the link' }))
      await vi.waitFor(() => expect(useFilesStore.getState().folder).toBe('agents/a/runs'))
      expect(openPanel).toHaveBeenCalledWith('files')
      expect(api.listFolder).toHaveBeenCalledWith('demo', 'agents/a/runs')
      expect(Object.keys(useWindowStore.getState().windows)).toEqual([RULES])
      useShellStore.setState({ opener: null })
      useFilesStore.getState().reset()
    })
  })

  it('the view toggle waits for a text body: no button and no key while loading or for a binary file', async () => {
    let finish: (content: FileContent) => void = () => {}
    vi.spyOn(api, 'readFile').mockReturnValue(new Promise((resolve) => (finish = resolve)))
    useWindowStore.getState().open(RULES, openArea())
    render(<FileWindow projectId="demo" path={RULES} />)
    expect(screen.queryByRole('button', TOGGLE)).toBeNull()
    const notPrevented = fireEvent.keyDown(document.body, { key: 'e', code: 'KeyE', ctrlKey: true })
    expect(notPrevented).toBe(true)
    expect(useWindowStore.getState().markdownView[RULES]).toBeUndefined()

    await act(async () => finish(fileContent({ path: RULES, text: null, binary: true })))
    expect(await screen.findByText('binary file — open in VS Code')).toBeTruthy()
    expect(screen.queryByRole('button', TOGGLE)).toBeNull()
    expect(fireEvent.keyDown(document.body, { key: 'e', code: 'KeyE', ctrlKey: true })).toBe(true)
  })

  it('names who wrote the file, from the history', async () => {
    const written: HistoryEntryView = {
      at: '2026-10-01T09:00:00Z',
      author: { id: 't1', kind: 'assistant' },
      canvas: [],
      command: 'WriteFile',
      during_runs: [],
      failed: null,
      files: [],
      id: 'e1',
      paths: [RULES],
      reason: null,
      reversible: true,
      seq: 1,
      skipped: [],
      state: 'live',
      summary: 'wrote rules.md',
      undo_of: [],
    }
    useHistoryStore.setState({ entries: [written] })
    openRules()
    await screen.findByRole('heading', { level: 1, name: 'Extract' })
    expect(screen.getByTestId('markdown-view').textContent).toContain('The Assistant')
  })

  it('a window that opens rendered holds focus in its rendered view, and Escape closes it', async () => {
    openRules()
    const view = await screen.findByRole('region', { name: 'Rendered Markdown' })
    expect(document.activeElement).toBe(view)
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: 'Escape' })
    expect(useWindowStore.getState().windows[RULES]).toBeUndefined()
  })

  it('the toggle key moves focus with the pane: rendered to raw to rendered, with no click between', async () => {
    openRules()
    const view = await screen.findByRole('region', { name: 'Rendered Markdown' })
    const press = () =>
      fireEvent.keyDown(document.activeElement as HTMLElement, { key: 'e', code: 'KeyE', ctrlKey: true })

    press()
    const editor = screen.getByTestId('editor-textarea')
    expect(useWindowStore.getState().markdownView[RULES]).toBe('raw')
    expect(document.activeElement).toBe(editor)

    press()
    expect(useWindowStore.getState().markdownView[RULES]).toBe('rendered')
    expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Rendered Markdown' }))
    expect(screen.getByTestId(`file-window-${RULES}`).contains(document.activeElement)).toBe(true)
    expect(view.isConnected).toBe(false)
  })

  it('a maximized rendered window: Escape restores it, a second Escape closes it, from the real focus', async () => {
    openRules()
    await screen.findByRole('region', { name: 'Rendered Markdown' })
    fireEvent.click(screen.getByRole('button', { name: 'Maximize' }))
    // The click moved focus to the button; give it back to the view, as a user's Tab would.
    screen.getByRole('region', { name: 'Rendered Markdown' }).focus()
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: 'Escape' })
    expect(useWindowStore.getState().windows[RULES].restoreTo).toBeNull()
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: 'Escape' })
    expect(useWindowStore.getState().windows[RULES]).toBeUndefined()
  })

  it('closing a rendered window hands focus to the rendered view of the window underneath', async () => {
    const other = 'agents/a/workflow/20-check/rules.md'
    vi.spyOn(api, 'readFile').mockImplementation((_project, path) =>
      Promise.resolve(fileContent({ path, text: `# ${path === other ? 'Check' : 'Extract'}` })),
    )
    useWindowStore.getState().open(other, openArea())
    useWindowStore.getState().open(RULES, openArea())
    render(
      <>
        <FileWindow projectId="demo" path={other} />
        <FileWindow projectId="demo" path={RULES} />
      </>,
    )
    await screen.findByRole('heading', { level: 1, name: 'Check' })
    await screen.findByRole('heading', { level: 1, name: 'Extract' })
    const regions = screen.getAllByRole('region', { name: 'Rendered Markdown' })
    const top = screen.getByTestId(`file-window-${RULES}`)
    ;(top.querySelector('.wc-md-scroll') as HTMLElement).focus()
    fireEvent.keyDown(document.activeElement as HTMLElement, { key: 'Escape' })
    expect(useWindowStore.getState().windows[RULES]).toBeUndefined()
    expect(document.activeElement).toBe(regions[0])
  })

  it('Escape in a maximized window restores it first, then closes it (R19)', async () => {
    vi.spyOn(api, 'readFile').mockResolvedValue(fileContent())
    useWindowStore.getState().open('agents/a/soul.md', openArea())
    render(<FileWindow projectId="demo" path="agents/a/soul.md" />)
    await screen.findByDisplayValue('hello')
    fireEvent.click(screen.getByRole('button', { name: 'Maximize' }))
    fireEvent.keyDown(screen.getByTestId('editor-textarea'), { key: 'Escape' })
    expect(useWindowStore.getState().windows['agents/a/soul.md'].restoreTo).toBeNull()
    fireEvent.keyDown(screen.getByTestId('editor-textarea'), { key: 'Escape' })
    expect(useWindowStore.getState().windows['agents/a/soul.md']).toBeUndefined()
  })
})

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError, PROJECT_IMPORT_BODY_MAX } from '../api/client'
import type { ProjectImportView } from '../api/types'
import { useAppStore } from '../store/appStore'
import { useProjectsStore } from '../store/projectsStore'
import { useToastStore } from '../store/toastStore'
import { ImportProjectButton } from './ImportProject'

/** A stored zip whose entries are empty: only the names matter here. */
function zipOf(names: string[]): File {
  const encoder = new TextEncoder()
  const locals: Uint8Array[] = []
  const centrals: Uint8Array[] = []
  let offset = 0
  for (const name of names) {
    const nameBytes = encoder.encode(name)
    const local = new Uint8Array(30 + nameBytes.length)
    const localView = new DataView(local.buffer)
    localView.setUint32(0, 0x04034b50, true)
    localView.setUint16(26, nameBytes.length, true)
    local.set(nameBytes, 30)
    const central = new Uint8Array(46 + nameBytes.length)
    const view = new DataView(central.buffer)
    view.setUint32(0, 0x02014b50, true)
    view.setUint16(28, nameBytes.length, true)
    view.setUint32(42, offset, true)
    central.set(nameBytes, 46)
    locals.push(local)
    centrals.push(central)
    offset += local.length
  }
  const size = centrals.reduce((sum, part) => sum + part.length, 0)
  const end = new Uint8Array(22)
  const endView = new DataView(end.buffer)
  endView.setUint32(0, 0x06054b50, true)
  endView.setUint16(8, names.length, true)
  endView.setUint16(10, names.length, true)
  endView.setUint32(12, size, true)
  endView.setUint32(16, offset, true)
  return new File([...locals, ...centrals, end] as BlobPart[], 'demo.zip', { type: 'application/zip' })
}

const WARNING_START =
  'An imported project is code from its sender: its scripts can read and change your other projects and reach the internet.'

const choose = (file: File) => {
  const input = screen.getByTestId('project-import-input') as HTMLInputElement
  fireEvent.change(input, { target: { files: [file] } })
}

const imported: ProjectImportView = {
  id: 'demo-2',
  agents: [
    { agent: 'extractor', model: 'glm' },
    { agent: 'writer', model: null },
  ],
}

beforeEach(() => {
  useToastStore.getState().reset()
  useAppStore.setState({ runtime: null })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('ImportProjectButton', () => {
  it('has a button and a hidden zip input', () => {
    render(<ImportProjectButton onImported={() => {}} />)
    expect(screen.getByRole('button', { name: 'Import project…' })).toBeTruthy()
    const input = screen.getByTestId('project-import-input') as HTMLInputElement
    expect(input.type).toBe('file')
    expect(input.accept).toBe('.zip,application/zip')
    expect(input.hidden).toBe(true)
  })

  it('says the file is code from its sender and how many scripts it holds', async () => {
    const post = vi.spyOn(api, 'importProject')
    render(<ImportProjectButton onImported={() => {}} />)
    choose(zipOf(['wocai-export.json', 'demo/agents/a/workflow/10-x/scripts/a.py', 'demo/agents/a/workflow/10-x/scripts/b.PY', 'demo/files/n.txt']))
    const dialog = await screen.findByRole('dialog', { name: 'Import project' })
    expect(dialog.textContent).toContain(`${WARNING_START} This file holds 2 scripts. Import it only from a person you trust.`)
    expect(dialog.textContent).toContain('demo.zip')
    expect(post).not.toHaveBeenCalled()
  })

  it('gives the sandbox-mode warning when the runtime says sandbox mode', async () => {
    useAppStore.setState({ runtime: { projects_root: 'C:\\Wocai\\projects', sandbox: true, copilot_version: null } })
    render(<ImportProjectButton onImported={() => {}} />)
    choose(zipOf(['wocai-export.json', 'demo/a.py']))
    const dialog = await screen.findByRole('dialog')
    expect(dialog.textContent).toContain(
      'An imported project is code from its sender: its scripts stay in the sandbox, but Copilot sends what it reads to the model. This file holds 1 script.',
    )
  })

  it('gives the mode-off warning when the runtime says mode off', async () => {
    useAppStore.setState({ runtime: { projects_root: 'C:\\Wocai\\projects', sandbox: false, copilot_version: null } })
    render(<ImportProjectButton onImported={() => {}} />)
    choose(zipOf(['wocai-export.json', 'demo/a.py']))
    const dialog = await screen.findByRole('dialog')
    expect(dialog.textContent).toContain(`${WARNING_START} This file holds 1 script.`)
  })

  it('says 1 script for one script', async () => {
    render(<ImportProjectButton onImported={() => {}} />)
    choose(zipOf(['wocai-export.json', 'demo/a.py']))
    const dialog = await screen.findByRole('dialog')
    expect(dialog.textContent).toContain('This file holds 1 script. Import it')
  })

  it('says it cannot count the scripts of a file that is not a zip', async () => {
    render(<ImportProjectButton onImported={() => {}} />)
    choose(new File(['not a zip at all, only text'], 'notes.zip'))
    const dialog = await screen.findByRole('dialog')
    expect(dialog.textContent).toContain(`${WARNING_START} Wocai could not count the scripts in this file. Import it only from a person you trust.`)
    expect(screen.getByRole('button', { name: 'Import' })).toBeTruthy()
  })

  it('imports, toasts the models and opens the new project', async () => {
    const post = vi.spyOn(api, 'importProject').mockResolvedValue(imported)
    const order: string[] = []
    const load = vi.fn().mockImplementation(async () => {
      order.push('load')
    })
    useProjectsStore.setState({ load })
    const onImported = vi.fn().mockImplementation(() => {
      order.push('open')
    })
    render(<ImportProjectButton onImported={onImported} />)
    const file = zipOf(['wocai-export.json', 'demo/a.py'])
    choose(file)
    await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    await waitFor(() => expect(onImported).toHaveBeenCalledWith('demo-2'))
    expect(post).toHaveBeenCalledWith(file, expect.any(AbortSignal))
    expect(order).toEqual(['load', 'open'])
    expect(useToastStore.getState().toasts).toEqual([
      expect.objectContaining({
        kind: 'info',
        message: 'Imported as "demo-2". extractor uses glm. writer uses the default Copilot model.',
      }),
    ])
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('refuses a file over the body limit before the upload', async () => {
    const post = vi.spyOn(api, 'importProject')
    render(<ImportProjectButton onImported={() => {}} />)
    const file = new File(['x'], 'big.zip')
    Object.defineProperty(file, 'size', { value: PROJECT_IMPORT_BODY_MAX + 1 })
    choose(file)
    const dialog = await screen.findByRole('dialog')
    expect(dialog.textContent).toContain('This file is larger than 1,032 MiB. Wocai cannot import it.')
    expect(screen.queryByRole('button', { name: 'Import' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(post).not.toHaveBeenCalled()
  })

  it('shows a refusal of the server inline', async () => {
    vi.spyOn(api, 'importProject').mockRejectedValue(
      new ApiError(400, 'import_refused', 'This file is not a Wocai export: it is not a zip file.'),
    )
    const onImported = vi.fn()
    render(<ImportProjectButton onImported={onImported} />)
    choose(zipOf(['wocai-export.json']))
    await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toBe('This file is not a Wocai export: it is not a zip file.')
    expect(screen.getByRole('dialog')).toBeTruthy()
    expect(onImported).not.toHaveBeenCalled()
    expect(useToastStore.getState().toasts).toEqual([])
  })

  it('shows names of the sender as plain text', async () => {
    vi.spyOn(api, 'importProject').mockResolvedValue({
      id: 'demo',
      agents: [{ agent: '<img src=x onerror=alert(1)>', model: '**bold**' }],
    })
    useProjectsStore.setState({ load: vi.fn().mockResolvedValue(undefined) })
    render(<ImportProjectButton onImported={() => {}} />)
    choose(zipOf(['wocai-export.json']))
    await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    await waitFor(() => expect(useToastStore.getState().toasts).toHaveLength(1))
    expect(useToastStore.getState().toasts[0].message).toContain('<img src=x onerror=alert(1)> uses **bold**.')
  })

  it('Escape closes the dialog and gives the focus back to the button', async () => {
    render(<ImportProjectButton onImported={() => {}} />)
    choose(zipOf(['wocai-export.json']))
    const dialog = await screen.findByRole('dialog')
    fireEvent.keyDown(dialog, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Import project…' }))
  })

  it('keeps the dialog on Escape while the upload runs and offers Stop', async () => {
    let answer: (value: ProjectImportView) => void = () => {}
    vi.spyOn(api, 'importProject').mockImplementation(() => new Promise((resolve) => (answer = resolve)))
    useProjectsStore.setState({ load: vi.fn().mockResolvedValue(undefined) })
    const onImported = vi.fn()
    const outer = vi.fn()
    render(
      <div onKeyDown={outer}>
        <ImportProjectButton onImported={onImported} />
      </div>,
    )
    choose(zipOf(['wocai-export.json']))
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    expect(screen.getByRole('status').textContent).toBe('Importing…')
    expect((screen.getByRole('button', { name: 'Import' }) as HTMLButtonElement).disabled).toBe(true)
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Stop' }))
    fireEvent.keyDown(dialog, { key: 'Escape' })
    expect(screen.getByRole('dialog')).toBeTruthy()
    expect(outer).not.toHaveBeenCalled()
    answer(imported)
    await waitFor(() => expect(onImported).toHaveBeenCalledWith('demo-2'))
  })

  it('Stop aborts an upload that never answers, reloads the list and says so', async () => {
    let signal: AbortSignal | undefined
    vi.spyOn(api, 'importProject').mockImplementation((_file, given) => {
      signal = given
      return new Promise(() => {})
    })
    const load = vi.fn().mockResolvedValue(undefined)
    useProjectsStore.setState({ load })
    const onImported = vi.fn()
    render(<ImportProjectButton onImported={onImported} />)
    choose(zipOf(['wocai-export.json']))
    await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    expect(signal?.aborted).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(signal?.aborted).toBe(true)
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(load).toHaveBeenCalledTimes(1)
    expect(useToastStore.getState().toasts).toEqual([
      expect.objectContaining({
        kind: 'info',
        message: 'The import was stopped. If the project shows in the list, the import had ended.',
      }),
    ])
    expect(onImported).not.toHaveBeenCalled()
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Import project…' }))
  })

  it('shows no error when the aborted request fails', async () => {
    vi.spyOn(api, 'importProject').mockImplementation(
      (_file, signal) =>
        new Promise((_resolve, reject) => {
          signal?.addEventListener('abort', () => reject(new ApiError(0, 'network', 'The operation was aborted.')))
        }),
    )
    useProjectsStore.setState({ load: vi.fn().mockResolvedValue(undefined) })
    render(<ImportProjectButton onImported={() => {}} />)
    choose(zipOf(['wocai-export.json']))
    await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
    await new Promise((resolve) => setTimeout(resolve, 10))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(useToastStore.getState().toasts).toHaveLength(1)
  })

  it('aborts the upload when the button unmounts', async () => {
    let signal: AbortSignal | undefined
    vi.spyOn(api, 'importProject').mockImplementation((_file, given) => {
      signal = given
      return new Promise(() => {})
    })
    const { unmount } = render(<ImportProjectButton onImported={() => {}} />)
    choose(zipOf(['wocai-export.json']))
    await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    unmount()
    expect(signal?.aborted).toBe(true)
  })

  it('closes the dialog even when the list never loads', async () => {
    vi.spyOn(api, 'importProject').mockResolvedValue(imported)
    useProjectsStore.setState({ load: vi.fn().mockImplementation(() => new Promise(() => {})) })
    render(<ImportProjectButton onImported={() => {}} />)
    choose(zipOf(['wocai-export.json']))
    await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('ignores a second file chosen during an upload', async () => {
    const post = vi.spyOn(api, 'importProject').mockImplementation(() => new Promise(() => {}))
    render(<ImportProjectButton onImported={() => {}} />)
    const first = zipOf(['wocai-export.json', 'demo/a.py'])
    choose(first)
    await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    choose(new File(['x'], 'other.zip'))
    await new Promise((resolve) => setTimeout(resolve, 10))
    expect(screen.getByRole('status').textContent).toBe('Importing…')
    expect(screen.getByText('demo.zip')).toBeTruthy()
    expect(post).toHaveBeenCalledTimes(1)
    expect(post).toHaveBeenCalledWith(first, expect.any(AbortSignal))
  })
})

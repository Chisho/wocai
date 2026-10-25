import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { ApiError, api, RANGE_MAX_BYTES } from '../api/client'
import type { ListingEntry } from '../api/types'
import type { RunView } from '../api/runTypes'
import { FileManager } from '../files/FileManager'
import { useFilesStore } from '../files/filesStore'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { useRunStore } from '../store/runStore'
import { Console } from './Console'

const T = '2026-10-01T10:00:00Z'
const FOLDER = 'agents/a/runs/r1'
const LOG = `${FOLDER}/run.log`

const dir = (path: string): ListingEntry => ({ name: path.slice(path.lastIndexOf('/') + 1), path, kind: 'dir', size: null, modified_at: T, items: 1 })
const file = (path: string): ListingEntry => ({ name: path.slice(path.lastIndexOf('/') + 1), path, kind: 'file', size: 10, modified_at: T, items: null })

const disk: Record<string, string> = {}
const folders: Record<string, ListingEntry[]> = {}

const r1: RunView = {
  project: 'demo', agent: 'a', agent_path: 'agents/a', kind: 'agent', status: 'finished', created_at: T,
  finished_at: T, resumed_at: null, model: { label: 'm', name: 'm' }, inputs: [], upstream: [], stages: [],
  usage: { prompt_tokens: 0, completion_tokens: 0, cached_tokens: 0 }, usage_known: true, cache_reported: false,
  masking_settings: null, masking_trigger_tokens: null, compaction_settings: null, compaction_trigger_tokens: null, reason: null, budget: null, script_limits: null, script: null, stage_run: null,
  run_id: 'r1',
}

beforeEach(() => {
  Object.assign(disk, { [LOG]: `${T} [tool_call] 10-x #1 read_file {"path": "files/a.csv"}\n` })
  Object.assign(folders, {
    files: [],
    environment: [],
    agents: [dir('agents/a')],
    'agents/a': [dir('agents/a/runs')],
    'agents/a/runs': [dir(FOLDER)],
    [FOLDER]: [file(LOG)],
  })
  vi.spyOn(api, 'readRange').mockImplementation(async (_p, path, offset, length = RANGE_MAX_BYTES) => {
    const text = disk[path]
    if (text === undefined) throw new ApiError(404, 'not_found', 'gone')
    const start = offset < 0 ? Math.max(0, text.length + offset) : offset
    const part = text.slice(start, start + length)
    return { path, offset: start, end: start + part.length, size: text.length, text: part }
  })
  vi.spyOn(api, 'listFolder').mockImplementation(async (_p, path) => {
    const entries = folders[path]
    if (!entries) throw new ApiError(404, 'not_found', 'gone')
    return { path, entries, hidden: 0, truncated: false }
  })
  useCanvasStore.getState().reset()
  useCanvasStore.setState({ projectId: 'demo' })
  useRunStore.getState().replaceRuns([r1])
  useFilesStore.getState().reset()
  useFilesStore.setState({ folder: FOLDER })
  useAppStore.setState({ runtime: null })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

it('a run deleted while the Console and the Files panel show it: the Console keeps its lines and says so, the Files panel goes up', async () => {
  render(
    <>
      <Console projectId="demo" />
      <FileManager projectId="demo" />
    </>,
  )
  expect(await screen.findByText('› read_file {"path": "files/a.csv"}')).toBeTruthy()
  expect(await screen.findByRole('option', { name: /run\.log/ })).toBeTruthy()

  // The server deletes the folder, then sends file.changed for it; the
  // socket reads the runs again (api/ws.ts), and the run is gone.
  delete disk[LOG]
  delete folders[FOLDER]
  folders['agents/a/runs'] = []
  act(() => {
    useRunStore.getState().replaceRuns([])
    useCanvasStore.getState().applyEvent({
      type: 'file.changed',
      seq: 10,
      payload: { path: FOLDER },
      author: { kind: 'user', id: 'local' },
    })
  })

  expect(await screen.findByText('This run was deleted. The lines below are what the Console showed.')).toBeTruthy()
  expect(screen.getByText('› read_file {"path": "files/a.csv"}')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Open run.log' })).toHaveProperty('disabled', true)
  await waitFor(() => expect(useFilesStore.getState().folder).toBe('agents/a/runs'))
  expect(await screen.findByText('This folder is empty.')).toBeTruthy()
})

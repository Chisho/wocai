import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { LISTING_DEBOUNCE_MS, useFolderListing } from './useFolderListing'
import { readRootIndexes, useScopeIndex } from './useScopeIndex'

let seq = 0
const changed = (path: string) =>
  act(() => useCanvasStore.getState().applyEvent({ type: 'file.changed', seq: (seq += 1), payload: { path }, author: { kind: 'user', id: 'local' } }))
const later = () => new Promise((resolve) => setTimeout(resolve, LISTING_DEBOUNCE_MS + 100))

beforeEach(() => {
  seq = 0
  useCanvasStore.getState().reset()
  useToastStore.getState().reset()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('useFolderListing', () => {
  it('pushes one toast for a run of failures, and a new one after a read that worked', async () => {
    const list = vi.spyOn(api, 'listFolder').mockRejectedValue(new ApiError(500, 'boom', 'the disk is gone'))
    const { result } = renderHook(() => useFolderListing('demo', 'files'))
    await waitFor(() => expect(result.current.failed).toBe(true))
    changed('files/a.txt')
    await later()
    changed('files/b.txt')
    await later()
    expect(list.mock.calls.length).toBeGreaterThanOrEqual(3)
    expect(useToastStore.getState().toasts).toHaveLength(1)

    list.mockResolvedValue({ path: 'files', entries: [], hidden: 0, truncated: false })
    changed('files/c.txt')
    await waitFor(() => expect(result.current.failed).toBe(false))
    list.mockRejectedValue(new ApiError(500, 'boom', 'the disk is gone again'))
    changed('files/d.txt')
    await waitFor(() => expect(useToastStore.getState().toasts).toHaveLength(2))
  })

  it('reads again for a path at any depth', async () => {
    const list = vi.spyOn(api, 'listFolder').mockResolvedValue({ path: 'files', entries: [], hidden: 0, truncated: false })
    const { result } = renderHook(() => useFolderListing('demo', 'files'))
    await waitFor(() => expect(result.current.listing).not.toBeNull())
    changed('files/notes/deep.md')
    await waitFor(() => expect(list).toHaveBeenCalledTimes(2))
  })

  it('a folder that is not there (404 not_found) is missing, with no toast', async () => {
    vi.spyOn(api, 'listFolder').mockRejectedValue(new ApiError(404, 'not_found', 'files/x is not a folder in this project'))
    const { result } = renderHook(() => useFolderListing('demo', 'files/x'))
    await waitFor(() => expect(result.current.missing).toBe(true))
    expect(result.current.failed).toBe(false)
    expect(useToastStore.getState().toasts).toHaveLength(0)
  })

  it('a project that is not there (404 project_not_found) is a failure, not a missing folder', async () => {
    vi.spyOn(api, 'listFolder').mockRejectedValue(new ApiError(404, 'project_not_found', "No project named 'demo'"))
    const { result } = renderHook(() => useFolderListing('demo', 'files'))
    await waitFor(() => expect(result.current.failed).toBe(true))
    expect(result.current.missing).toBe(false)
    expect(useToastStore.getState().toasts).toHaveLength(1)
  })

  it('a tree node (report false) pushes no toast', async () => {
    vi.spyOn(api, 'listFolder').mockRejectedValue(new ApiError(500, 'boom', 'the disk is gone'))
    const { result } = renderHook(() => useFolderListing('demo', 'files', false))
    await waitFor(() => expect(result.current.failed).toBe(true))
    expect(useToastStore.getState().toasts).toHaveLength(0)
  })
})

describe('readRootIndexes', () => {
  it('takes a root that is not there (404 not_found) as a root with no file', async () => {
    vi.spyOn(api, 'fileIndex').mockImplementation(async (_p, root) => {
      if (root === 'agents') throw new ApiError(404, 'not_found', 'agents/ is not a folder in this project')
      return { root, truncated: false, paths: [`${root}/a.txt`] }
    })
    await expect(readRootIndexes('demo', ['files', 'agents'])).resolves.toEqual({ paths: ['files/a.txt'], truncated: false })
  })

  it('throws for a project that is not there (404 project_not_found), and gives no empty list', async () => {
    const gone = new ApiError(404, 'project_not_found', "No project named 'demo'")
    vi.spyOn(api, 'fileIndex').mockRejectedValue(gone)
    await expect(readRootIndexes('demo', ['files', 'agents'])).rejects.toBe(gone)
  })
})

describe('useScopeIndex', () => {
  it('shows loading, not the old failure, while a retry runs', async () => {
    const index = vi.spyOn(api, 'fileIndex').mockRejectedValue(new ApiError(500, 'boom', 'the disk is gone'))
    const { result } = renderHook(() => useScopeIndex('demo', 'inputs', true))
    await waitFor(() => expect(result.current.failed).toBe(true))
    index.mockReturnValue(new Promise(() => undefined))
    act(() => result.current.reload())
    expect(result.current.failed).toBe(false)
    expect(result.current.paths).toBeNull()
  })

  it('pushes one toast for a run of failures', async () => {
    const index = vi.spyOn(api, 'fileIndex').mockRejectedValue(new ApiError(500, 'boom', 'the disk is gone'))
    const { result } = renderHook(() => useScopeIndex('demo', 'inputs', true))
    await waitFor(() => expect(result.current.failed).toBe(true))
    const calls = index.mock.calls.length
    changed('files/a.txt')
    await waitFor(() => expect(index.mock.calls.length).toBeGreaterThan(calls))
    await later()
    expect(useToastStore.getState().toasts).toHaveLength(1)
  })
})

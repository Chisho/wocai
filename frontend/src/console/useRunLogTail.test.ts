import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api, RANGE_MAX_BYTES } from '../api/client'
import { useCanvasStore } from '../store/canvasStore'
import { TAIL_MAX_LINES, useRunLogTail } from './useRunLogTail'

const LOG = 'agents/a/runs/r1/run.log'
const disk: { text: string | null; failure: ApiError | null } = { text: null, failure: null }
let seq = 0

function change(path = LOG) {
  seq += 1
  act(() =>
    useCanvasStore.getState().applyEvent({ type: 'file.changed', seq, payload: { path }, author: { kind: 'agent_run', id: 'r1' } }),
  )
}

const flush = async (ms = 0) => {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

beforeEach(() => {
  vi.useFakeTimers()
  useCanvasStore.getState().reset()
  seq = 0
  disk.failure = null
  // ASCII only: one character is one byte.
  vi.spyOn(api, 'readRange').mockImplementation(async (_p, path, offset, length = RANGE_MAX_BYTES) => {
    if (disk.failure) throw disk.failure
    if (disk.text === null) throw new ApiError(404, 'not_found', 'gone')
    const start = offset < 0 ? Math.max(0, disk.text.length + offset) : offset
    const text = disk.text.slice(start, start + length)
    return { path, offset: start, end: start + text.length, size: disk.text.length, text }
  })
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

describe('useRunLogTail (R8)', () => {
  it('first reads the last 256 KiB, and keeps whole lines only', async () => {
    disk.text = 'a\nb\npart'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    expect(api.readRange).toHaveBeenCalledWith('demo', LOG, -RANGE_MAX_BYTES)
    expect(result.current).toEqual({ text: 'a\nb\n', gone: false, cut: false })
  })

  it('reads from the last offset 250 ms after a change', async () => {
    disk.text = 'a\nb\npart'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    disk.text = 'a\nb\npartial\nc\n'
    change()
    await flush(249)
    expect(api.readRange).toHaveBeenCalledTimes(1)
    await flush(1)
    expect(api.readRange).toHaveBeenLastCalledWith('demo', LOG, 4)
    expect(result.current.text).toBe('a\nb\npartial\nc\n')
  })

  it('makes one read for a burst of changes', async () => {
    disk.text = 'a\n'
    renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    for (let i = 0; i < 5; i += 1) {
      disk.text += `line ${i}\n`
      change()
      await flush(40)
    }
    await flush(250)
    expect(api.readRange).toHaveBeenCalledTimes(2)
  })

  it('drops the cut first line when the file is larger than one read', async () => {
    disk.text = 'z'.repeat(RANGE_MAX_BYTES) + '\nlast\n'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    expect(result.current.text).toBe('last\n')
  })

  it('reads the file again from its end when it became shorter', async () => {
    disk.text = 'a\nb\n'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    disk.text = 'x\n'
    change()
    await flush(250)
    expect(result.current.text).toBe('x\n')
  })

  it('says the file is gone and keeps the text when its run folder is deleted', async () => {
    disk.text = 'a\n'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    disk.text = null
    change('agents/a/runs/r1')
    await flush(250)
    expect(result.current).toEqual({ text: 'a\n', gone: true, cut: false })
  })

  it('a project that is not there (404 project_not_found) is not a gone log: it keeps what is shown', async () => {
    disk.text = 'a\n'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    disk.failure = new ApiError(404, 'project_not_found', "No project named 'demo'")
    change()
    await flush(250)
    expect(api.readRange).toHaveBeenCalledTimes(2)
    expect(result.current).toEqual({ text: 'a\n', gone: false, cut: false })
  })

  it('gives nothing for no path', () => {
    const { result } = renderHook(() => useRunLogTail('demo', null))
    expect(result.current).toEqual({ text: '', gone: false, cut: false })
    expect(api.readRange).not.toHaveBeenCalled()
  })

  it('keeps only the last lines of a very long log, and says it cut', async () => {
    const lines = (from: number, to: number) => Array.from({ length: to - from }, (_, i) => `l${from + i}\n`).join('')
    disk.text = lines(0, TAIL_MAX_LINES + 500)
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    expect(result.current.cut).toBe(true)
    expect(result.current.text.startsWith('l500\n')).toBe(true)
    expect(result.current.text.split('\n')).toHaveLength(TAIL_MAX_LINES + 1)

    disk.text += lines(TAIL_MAX_LINES + 500, TAIL_MAX_LINES + 700)
    change()
    await flush(250)
    expect(result.current.text.startsWith('l700\n')).toBe(true)
    expect(result.current.text.endsWith(`l${TAIL_MAX_LINES + 699}\n`)).toBe(true)
    expect(result.current.text.split('\n')).toHaveLength(TAIL_MAX_LINES + 1)
  })

  it('does not say it cut a log that fits', async () => {
    disk.text = 'a\nb\n'
    const { result } = renderHook(() => useRunLogTail('demo', LOG))
    await flush()
    expect(result.current.cut).toBe(false)
  })
})

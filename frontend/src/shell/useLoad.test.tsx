import { act, renderHook } from '@testing-library/react'
import { StrictMode } from 'react'
import { describe, expect, it, vi } from 'vitest'

import { useLoad } from './useLoad'

/** A promise the test settles by hand, so no step depends on timing. */
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (failure: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

describe('useLoad', () => {
  it('is loading until the request answers, then ready with its value', async () => {
    const request = deferred<string>()
    const load = () => request.promise
    const { result } = renderHook(() => useLoad(load))
    expect(result.current.state).toEqual({ status: 'loading' })

    await act(async () => request.resolve('hello'))
    expect(result.current.state).toEqual({ status: 'ready', value: 'hello' })
  })

  it('reports a failure once through onError and ends failed; retry loads again', async () => {
    const first = deferred<string>()
    const second = deferred<string>()
    const load = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const onError = vi.fn()
    const { result } = renderHook(() => useLoad(load, { onError }))

    await act(async () => first.reject(new Error('nope')))
    expect(result.current.state).toEqual({ status: 'failed' })
    expect(onError).toHaveBeenCalledTimes(1)

    act(() => result.current.retry())
    expect(result.current.state).toEqual({ status: 'loading' })
    await act(async () => second.resolve('again'))
    expect(result.current.state).toEqual({ status: 'ready', value: 'again' })
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('drops the late answer of an older request when reloadOn changes', async () => {
    const old = deferred<string>()
    const fresh = deferred<string>()
    const load = vi.fn().mockReturnValueOnce(old.promise).mockReturnValueOnce(fresh.promise)
    const { result, rerender } = renderHook(({ seq }) => useLoad(load, { reloadOn: seq }), {
      initialProps: { seq: 1 },
    })

    rerender({ seq: 2 })
    expect(result.current.state).toEqual({ status: 'loading' })
    await act(async () => fresh.resolve('new'))
    await act(async () => old.resolve('stale'))
    expect(result.current.state).toEqual({ status: 'ready', value: 'new' })
  })

  it('set replaces the value; an updater changes a loaded value only', async () => {
    const request = deferred<{ n: number }>()
    const load = () => request.promise
    const { result } = renderHook(() => useLoad(load))

    act(() => result.current.set((current) => ({ n: current.n + 1 })))
    expect(result.current.state).toEqual({ status: 'loading' })

    await act(async () => request.resolve({ n: 1 }))
    act(() => result.current.set((current) => ({ n: current.n + 1 })))
    expect(result.current.state).toEqual({ status: 'ready', value: { n: 2 } })

    act(() => result.current.set({ n: 10 }))
    expect(result.current.state).toEqual({ status: 'ready', value: { n: 10 } })
  })

  it('under StrictMode, keeps only the answer of the request the second mount started', async () => {
    const first = deferred<string>()
    const second = deferred<string>()
    const load = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const onError = vi.fn()
    const { result } = renderHook(() => useLoad(load, { onError }), { wrapper: StrictMode })
    // Mount, the simulated unmount, and the mount again: two requests.
    expect(load).toHaveBeenCalledTimes(2)

    await act(async () => second.resolve('kept'))
    await act(async () => first.reject(new Error('from the discarded mount')))
    expect(result.current.state).toEqual({ status: 'ready', value: 'kept' })
    expect(onError).not.toHaveBeenCalled()
  })
})

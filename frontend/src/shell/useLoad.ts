import { useCallback, useEffect, useRef, useState } from 'react'

import { FAILED, LOADING, ready, type LoadState } from './loadState'

/** Which request a settled state answers: the loader, the retry count and
 *  the caller's reload key it was started with. */
interface Settled<T> {
  load: () => Promise<T>
  tick: number
  reloadOn: unknown
  state: LoadState<T>
}

export interface Loaded<T> {
  state: LoadState<T>
  /** Loads again from scratch (the `LoadFailed` Retry button). */
  retry: () => void
  /** Replaces the loaded value with one the caller already has — a save's
   *  own answer, a background re-read. An updater runs only on a value that
   *  is loaded; a plain value also ends a failed or pending load. */
  set: (next: T | ((current: T) => T)) => void
}

/**
 * The "fetch once, render it" effect every pane repeated (Phase 7): start
 * `load`, keep only the answer of the latest request, and give back a
 * `LoadState` for the pane to switch on.
 *
 * A new request — `load` changed identity (memoize it on what it reads),
 * `reloadOn` changed (a `file.changed` counter, say), or `retry` — shows as
 * `loading` at once. That is derived during render from which request the
 * stored answer belongs to, so the effect never sets state synchronously
 * (the lint rule `set-state-in-effect`) and a late answer to an older
 * request is dropped.
 *
 * `onError` runs once per failed request (a toast with the server's
 * reason); the pane itself only needs to know that it failed.
 */
export function useLoad<T>(
  load: () => Promise<T>,
  options: { reloadOn?: unknown; onError?: (failure: unknown) => void } = {},
): Loaded<T> {
  const { reloadOn, onError } = options
  const [tick, setTick] = useState(0)
  const [settled, setSettled] = useState<Settled<T> | null>(null)
  const onErrorRef = useRef(onError)
  const requestRef = useRef({ load, tick, reloadOn })

  useEffect(() => {
    onErrorRef.current = onError
  }, [onError])

  useEffect(() => {
    requestRef.current = { load, tick, reloadOn }
    let cancelled = false
    load().then(
      (value) => {
        if (!cancelled) setSettled({ load, tick, reloadOn, state: ready(value) })
      },
      (failure: unknown) => {
        if (cancelled) return
        onErrorRef.current?.(failure)
        setSettled({ load, tick, reloadOn, state: FAILED })
      },
    )
    return () => {
      cancelled = true
    }
  }, [load, tick, reloadOn])

  const current = settled !== null && settled.load === load && settled.tick === tick && settled.reloadOn === reloadOn
  const state = current ? settled.state : LOADING

  const retry = useCallback(() => setTick((value) => value + 1), [])

  const set = useCallback((next: T | ((current: T) => T)) => {
    setSettled((previous) => {
      if (typeof next !== 'function') return { ...requestRef.current, state: ready(next) }
      if (previous === null || previous.state.status !== 'ready') return previous
      return { ...previous, state: ready((next as (current: T) => T)(previous.state.value)) }
    })
  }, [])

  return { state, retry, set }
}

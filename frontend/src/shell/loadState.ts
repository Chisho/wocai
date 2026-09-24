/**
 * The three states a "fetch once, render it" pane can be in (D13a follow-up,
 * TASK-051b fix round 1). Before this, several panes used `T | null`, with
 * `null` doing double duty for "still loading" and "the fetch failed" — a
 * failed fetch left the pane reading "Loading…" forever, with only a
 * five-second toast as the record. `LoadFailed` (`LoadFailed.tsx`) is the
 * terminal rendering every one of these switches to; the toast still carries
 * the specific reason, this only ever decides which of three fixed states to
 * show.
 */
export type LoadState<T> = { status: 'loading' } | { status: 'ready'; value: T } | { status: 'failed' }

export const LOADING: LoadState<never> = { status: 'loading' }
export const FAILED: LoadState<never> = { status: 'failed' }

export function ready<T>(value: T): LoadState<T> {
  return { status: 'ready', value }
}

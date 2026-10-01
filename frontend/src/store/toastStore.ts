import { create } from 'zustand'

/**
 * The app's one error/confirmation channel (D13a/B3, TASK-051b). Every
 * screen that used to grow its own `error, setError` pair and its own inline
 * `<div>` pushes here instead — `client.ts`'s `ApiError.message` is the usual
 * payload, but `push` takes any string, so a non-API confirmation (a client-
 * side refusal Canvas.tsx used to render inline) uses the same path. Inline
 * form validation and the history undo/redo conflict dialog are the two
 * exceptions (D13a) and stay exactly where they render today.
 */
export type ToastKind = 'error' | 'info'

export interface Toast {
  id: number
  kind: ToastKind
  message: string
}

/** How long a toast of the kind `info` stays up before it dismisses itself.
 *  An error stays until the user closes it (Toast.md). */
export const TOAST_AUTO_DISMISS_MS = 5000

/** How many toasts show at once — the oldest falls off the end rather than
 *  the list growing without bound while several calls fail in a row. */
export const TOAST_LIMIT = 4

let nextId = 1

/** The live dismiss timer of each toast that has one. */
const timers = new Map<number, ReturnType<typeof setTimeout>>()

function stopTimer(id: number): void {
  const timer = timers.get(id)
  if (timer === undefined) return
  clearTimeout(timer)
  timers.delete(id)
}

interface ToastState {
  toasts: Toast[]
  push: (toast: { kind: ToastKind; message: string }) => void
  dismiss: (id: number) => void
  /** The pointer is over the toast: its timer stops. */
  hold: (id: number) => void
  /** The pointer left the toast: its timer starts again, in full. */
  release: (id: number) => void
  /** Test-only: drops every toast and resets the id counter, so assertions
   *  never depend on ids a previous test handed out. */
  reset: () => void
}

export const useToastStore = create<ToastState>((set, get) => ({
  toasts: [],

  push: ({ kind, message }) => {
    const id = nextId++
    const kept = [...get().toasts, { id, kind, message }].slice(-TOAST_LIMIT)
    for (const { id: shown } of get().toasts) {
      if (!kept.some((toast) => toast.id === shown)) stopTimer(shown)
    }
    set({ toasts: kept })
    get().release(id)
  },

  dismiss: (id) => {
    stopTimer(id)
    set((state) => ({ toasts: state.toasts.filter((toast) => toast.id !== id) }))
  },

  hold: (id) => stopTimer(id),

  release: (id) => {
    stopTimer(id)
    const toast = get().toasts.find((item) => item.id === id)
    if (toast === undefined || toast.kind === 'error') return
    timers.set(id, setTimeout(() => get().dismiss(id), TOAST_AUTO_DISMISS_MS))
  },

  reset: () => {
    for (const id of [...timers.keys()]) stopTimer(id)
    nextId = 1
    set({ toasts: [] })
  },
}))

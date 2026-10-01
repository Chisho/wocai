import { CircleAlert, Info, X } from 'lucide-react'

import { useToastStore } from '../store/toastStore'

/**
 * The one place a failed call or a client-side refusal reaches the screen
 * (D13a/B3, TASK-051b): rendered once, from `App.tsx`, over the whole shell,
 * so no panel needs its own error banner. `toastStore.ts` owns the list and
 * the timers (an error has none; the pointer over a toast stops its timer); this component only renders it (Toast.md: a
 * floating `.wc-toast`, an icon in the status color, `role="alert"` for an
 * error and `role="status"` for the rest) and wires the manual dismiss
 * button.
 */
export function Toasts() {
  const toasts = useToastStore((s) => s.toasts)
  const dismiss = useToastStore((s) => s.dismiss)
  const hold = useToastStore((s) => s.hold)
  const release = useToastStore((s) => s.release)

  if (toasts.length === 0) return null

  return (
    <div className="wc-toast-stack">
      {toasts.map((toast) => {
        const Icon = toast.kind === 'error' ? CircleAlert : Info
        return (
          <div
            key={toast.id}
            className={`wc-toast wc-float ${toast.kind}`}
            role={toast.kind === 'error' ? 'alert' : 'status'}
            onPointerEnter={() => hold(toast.id)}
            onPointerLeave={() => release(toast.id)}
          >
            <Icon className="wc-icon wc-toast-icon" aria-hidden="true" strokeWidth={1.5} />
            <span className="wc-toast-body">{toast.message}</span>
            <button type="button" className="wc-icon-btn" aria-label="Dismiss" title="Dismiss" onClick={() => dismiss(toast.id)}>
              <X className="wc-icon sm" aria-hidden="true" strokeWidth={1.5} />
            </button>
          </div>
        )
      })}
    </div>
  )
}

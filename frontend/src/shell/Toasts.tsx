import { useToastStore } from '../store/toastStore'

/**
 * The one place a failed call or a client-side refusal reaches the screen
 * (D13a/B3, TASK-051b): rendered once, from `App.tsx`, over the whole shell,
 * so no panel needs its own error banner. `toastStore.ts` owns the list and
 * the auto-dismiss timer; this component only renders it and wires the
 * manual dismiss button.
 */
export function Toasts() {
  const toasts = useToastStore((s) => s.toasts)
  const dismiss = useToastStore((s) => s.dismiss)

  if (toasts.length === 0) return null

  return (
    <ul className="toasts" aria-live="polite">
      {toasts.map((toast) => (
        <li key={toast.id} className={`toast toast-${toast.kind}`}>
          <span>{toast.message}</span>
          <button type="button" aria-label="Dismiss" onClick={() => dismiss(toast.id)}>
            ✕
          </button>
        </li>
      ))}
    </ul>
  )
}

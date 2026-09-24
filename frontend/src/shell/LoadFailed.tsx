/**
 * The terminal state a fetch-once pane renders when its initial load fails
 * (D13a follow-up, TASK-051b fix round 1) — instead of staying on "Loading…"
 * forever with only a toast as the record. The toast (fired by the caller,
 * once, at the point of failure) still carries the specific reason; this is
 * deliberately generic so it never duplicates that message.
 */
export function LoadFailed({ what, onRetry }: { what: string; onRetry: () => void }) {
  return (
    <div className="inspector-error load-failed" role="alert">
      <span>{`Couldn't load ${what}.`}</span>
      <button type="button" onClick={onRetry}>
        Retry
      </button>
    </div>
  )
}

import type { HistoryConflict } from '../api/historyTypes'

export function ConflictDialog({
  conflicts,
  onForce,
  onCancel,
}: {
  conflicts: HistoryConflict[]
  onForce: () => void
  onCancel: () => void
}) {
  return (
    <div className="conflict-dialog" role="dialog" aria-modal="true" aria-label="Undo conflict">
      <p>
        {conflicts.length} change{conflicts.length === 1 ? '' : 's'} since would be lost or cannot
        be reversed:
      </p>
      <ul>
        {conflicts.map((c) => (
          <li key={`${c.target}:${c.why}`}>
            <code>{c.target}</code> — {c.why}
            {c.by ? ` (by ${c.by})` : ''}
          </li>
        ))}
      </ul>
      <div className="conflict-dialog-actions">
        <button type="button" onClick={onCancel}>
          Keep everything
        </button>
        <button type="button" onClick={onForce}>
          Undo the rest anyway
        </button>
      </div>
    </div>
  )
}

import { useState } from 'react'

import { DiffView } from './DiffView'

/**
 * D8a's stale-save guard, shown inside the file window itself rather than
 * through the toast (D13a: "a 409 conflict from a save is handled by its
 * window, not the toast") — a save the server refused because the file
 * changed on disk since this window loaded it, or a `file.changed` for this
 * path arriving while the draft is dirty (shown proactively, before the user
 * even tries to save). `diskText`/`draftText` are only fetched when the user
 * actually asks to see them (`onShowDiff` is lazy) — most conflicts resolve
 * with Reload or Overwrite and never need a diff at all.
 */
export function ConflictBar({
  proactive,
  onReload,
  onOverwrite,
  onFetchDiff,
}: {
  /** True for "changed on disk" (a live `file.changed` while dirty); false
   *  for a save the server actually refused. Same three actions either way. */
  proactive: boolean
  onReload: () => void
  onOverwrite: () => void
  onFetchDiff: () => Promise<{ disk: string; draft: string }>
}) {
  const [diff, setDiff] = useState<{ disk: string; draft: string } | null>(null)

  const toggleDiff = () => {
    if (diff) {
      setDiff(null)
      return
    }
    void onFetchDiff().then(setDiff)
  }

  return (
    <div className="conflict-bar" role="alert">
      <p>
        {proactive
          ? 'This file changed on disk.'
          : 'This file changed on disk since it was loaded — the save was refused.'}
      </p>
      <div className="conflict-bar-actions">
        <button type="button" onClick={onReload}>
          Reload
        </button>
        <button type="button" onClick={onOverwrite}>
          Overwrite
        </button>
        <button type="button" onClick={toggleDiff}>
          {diff ? 'Hide diff' : 'Show diff'}
        </button>
      </div>
      {diff && <DiffView disk={diff.disk} draft={diff.draft} />}
    </div>
  )
}

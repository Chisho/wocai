import { useAppStore } from '../store/appStore'
import { useHistoryStore } from '../store/historyStore'
import { authorLabel, entryLabel } from './format'

/** Docked, resized and closed by the shell (`shell/Layout.tsx`, D7) like
 *  every other panel — its own tab carries the close control now. */
export function HistoryPanel() {
  const entries = useHistoryStore((s) => s.entries)
  const defaults = useAppStore((s) => s.settings?.defaults ?? null)
  return (
    <aside className="history-panel" aria-label="History">
      <header className="history-bar">
        <span>History</span>
      </header>
      <ol className="history-list">
        {entries.length === 0 && <li className="history-empty">No changes yet.</li>}
        {entries.map((e) => (
          <li
            key={e.id}
            className={`history-row history-${e.state}${e.reversible ? '' : ' history-locked'}${e.failed ? ' history-failed' : ''}`}
            title={`${entryLabel(e)} · ${e.reversible ? e.at : `${e.reason ?? 'not reversible'} · ${e.at}`}`}
          >
            <span className="history-summary">{e.summary}</span>
            <span className="history-author">{authorLabel(e.author)}</span>
          </li>
        ))}
      </ol>
      <footer className="history-footer">
        {defaults
          ? `History keeps the last ${defaults.history_max_entries.toLocaleString()} changes and ${Math.round(defaults.history_max_bytes / (1024 * 1024))} MB of content per project.`
          : 'History is capped per project.'}{' '}
        It is not version control — put the project folder in git for that.
      </footer>
    </aside>
  )
}

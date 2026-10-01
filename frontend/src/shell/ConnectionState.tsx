import type { Connection } from '../store/canvasStore'

const WORDS: Readonly<Record<Connection, string | null>> = {
  open: null,
  connecting: 'Connecting',
  closed: 'Offline · reconnecting',
}

/** The socket state in the toolbar (Toolbar.md): connected is a green dot
 *  only, with "Connected" as its tooltip; any other state is an amber dot
 *  and the word. */
export function ConnectionState({ connection }: { connection: Connection }) {
  const word = WORDS[connection]
  return (
    <span className={`conn conn-${connection}`} role="status" title={word ?? 'Connected'}>
      <span className={`wc-dot ${connection === 'open' ? 'success' : 'warning'}`} aria-hidden="true" />
      {word ?? <span className="visually-hidden">Connected</span>}
    </span>
  )
}

import { useMemo } from 'react'

import { useHistoryStore } from '../store/historyStore'
import { splitPath } from '../windows/paths'
import { useOpenWindow } from '../windows/useOpenWindow'
import { Markdown } from './Markdown'
import { formatBytes, formatWhen, writerOf } from './meta'

/**
 * The rendered view of a Markdown file window (MarkdownViewer.md): a meta
 * line (who wrote it, its size, when — R22; "Read-only" for a run file),
 * then the file in a 68-character column. Links to project files open them
 * in a file window. The view shows the file and nothing more.
 */
export function MarkdownView({ path, text, readOnly }: { path: string; text: string; readOnly: boolean }) {
  const openWindow = useOpenWindow()
  const entries = useHistoryStore((s) => s.entries)
  const writer = useMemo(() => writerOf(path, entries), [path, entries])
  const bytes = useMemo(() => new TextEncoder().encode(text).length, [text])

  return (
    <div className="wc-md-scroll" data-testid="markdown-view">
      <p className="wc-md-meta">
        {writer.who && <span>{writer.who}</span>}
        <span>{formatBytes(bytes)}</span>
        {writer.at && <time dateTime={writer.at}>{formatWhen(writer.at)}</time>}
        {readOnly && <span>Read-only</span>}
      </p>
      <Markdown text={text} basePath={splitPath(path).folder} onOpenProjectFile={openWindow} />
    </div>
  )
}

import { useEffect, useMemo, useRef } from 'react'

import { useHistoryStore } from '../store/historyStore'
import { splitPath } from '../windows/paths'
import { useOpenWindow } from '../windows/useOpenWindow'
import { Markdown } from './Markdown'
import { formatBytes, formatWhen, writerOf } from './meta'

/**
 * The rendered view of a Markdown file window (MarkdownViewer.md): a meta
 * line (who wrote it, its size, when — R22; "Read-only" for a run file),
 * then the file in a 68-character column. Links to project files open them
 * in a file window. The view shows the file and nothing more. It is a
 * focusable region, so the window's keys reach it.
 */
export function MarkdownView({ path, text, readOnly }: { path: string; text: string; readOnly: boolean }) {
  const openWindow = useOpenWindow()
  const entries = useHistoryStore((s) => s.entries)
  const writer = useMemo(() => writerOf(path, entries), [path, entries])
  const bytes = useMemo(() => new TextEncoder().encode(text).length, [text])
  // The view takes focus when it appears (a window opened rendered, or the
  // toggle): Escape and the toggle key work from the first moment, and the
  // keys scroll the text.
  const scrollRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    scrollRef.current?.focus()
  }, [])

  return (
    <div
      ref={scrollRef}
      className="wc-md-scroll"
      data-testid="markdown-view"
      role="region"
      aria-label="Rendered Markdown"
      tabIndex={0}
    >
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

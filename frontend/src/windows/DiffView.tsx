import { useEffect, useRef } from 'react'
import { MergeView } from '@codemirror/merge'
import { EditorState } from '@codemirror/state'
import { EditorView } from '@codemirror/view'

import { editorTheme } from './editorTheme'

/**
 * A read-only side-by-side diff of the file on disk against the unsaved
 * draft (D8a's "Show diff") — a vanilla CodeMirror `MergeView`, not
 * `@uiw/react-codemirror` (which wraps a single `EditorView`; the merge
 * addon manages its own pair). Mounted once per `(disk, draft)` pair and torn
 * down on unmount or when either side changes — `MergeView` has no prop-driven
 * update path of its own.
 */
export function DiffView({ disk, draft }: { disk: string; draft: string }) {
  const containerRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const parent = containerRef.current
    if (!parent) return
    const extensions = [EditorState.readOnly.of(true), EditorView.editable.of(false), editorTheme]
    const view = new MergeView({
      a: { doc: disk, extensions },
      b: { doc: draft, extensions },
      parent,
      gutter: true,
      collapseUnchanged: {},
    })
    return () => view.destroy()
  }, [disk, draft])

  return <div className="diff-view" data-testid="diff-view" ref={containerRef} />
}

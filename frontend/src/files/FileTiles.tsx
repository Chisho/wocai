import { useEffect, useImperativeHandle, useRef, useState, type DragEvent, type KeyboardEvent, type MouseEvent, type ReactNode, type Ref, type RefObject } from 'react'
import { File as FileIcon, FileCode, FileSpreadsheet, FileText, Folder, Image as ImageIcon } from 'lucide-react'

import { api } from '../api/client'
import type { ListingEntry } from '../api/types'
import { ROVING_ATTR, useRovingList } from '../design/useRovingList'
import { formatWhen } from '../time'
import { isImagePath, splitPath } from '../windows/paths'
import { extensionOf, formatSize, itemsLabel } from './format'
import { FILE_DRAG_TYPE } from './transfer'

/** A larger image shows a glyph, not a thumbnail (R10). */
export const THUMBNAIL_MAX_BYTES = 5_242_880
/** A text thumbnail shows the first 2 KiB of the file (R10). */
export const TEXT_HEAD_BYTES = 2_048

const TEXT_EXTENSIONS = new Set(['py', 'md', 'csv', 'txt', 'json'])
const HEAD_CACHE_LIMIT = 500

// The text heads read in this session, by project, path and version. A
// new version of a file is a new key, so a changed file is read again.
const heads = new Map<string, string>()

function rememberHead(key: string, text: string) {
  if (heads.size >= HEAD_CACHE_LIMIT) heads.delete(heads.keys().next().value as string)
  heads.set(key, text)
}

export interface Marks {
  notOnCanvas: ReadonlySet<string>
  notDeclared: ReadonlySet<string>
}

export interface TileHandlers {
  onSelect: (path: string, additive: boolean) => void
  onOpen: (entry: ListingEntry) => void
  onMenu: (entry: ListingEntry, x: number, y: number, opener: HTMLElement) => void
}

/** What the Files panel asks of the tiles: where the focus goes when a
 *  tile is gone. */
export interface TilesHandle {
  /** Focus the tile of `path`; false when there is none. */
  focusTile: (path: string) => boolean
  /** Focus the tile that holds the Tab stop. */
  focusList: () => boolean
}

/**
 * The current folder (or the search results) as tiles or as a list: a
 * multi-select listbox and one Tab stop (the arrow keys, Home and End move
 * the focus; Enter opens, Space selects).
 */
export function FileTiles({
  projectId,
  entries,
  view,
  marks,
  selected,
  showFolder,
  handlers,
  ref,
}: {
  projectId: string
  entries: ListingEntry[]
  view: 'grid' | 'list'
  marks: Marks
  selected: ReadonlySet<string>
  /** Search results come from many folders: the meta line names the folder. */
  showFolder: boolean
  handlers: TileHandlers
  ref?: Ref<TilesHandle>
}) {
  const now = new Date()
  const roving = useRovingList(
    entries.map((entry) => entry.path),
    (path) => selected.has(path),
  )
  useImperativeHandle(ref, () => ({ focusTile: roving.focusKey, focusList: roving.focusStop }))
  if (view === 'list') {
    return (
      <ul className="wc-list wc-files-list" role="listbox" aria-label="Files" aria-multiselectable="true" {...roving.listProps}>
        {entries.map((entry) => (
          <li key={entry.path} {...itemProps(entry, selected, handlers, roving.tabIndexOf(entry.path))} className="wc-list-row">
            <EntryIcon entry={entry} />
            <span className="wc-name">{entry.name}</span>
            <Mark path={entry.path} marks={marks} />
            <span className="wc-meta">{showFolder ? splitPath(entry.path).folder : sizeOf(entry)}</span>
            <span className="wc-meta">{entry.modified_at ? formatWhen(entry.modified_at, now) : ''}</span>
          </li>
        ))}
      </ul>
    )
  }
  return (
    <div className="wc-tiles" role="listbox" aria-label="Files" aria-multiselectable="true" {...roving.listProps}>
      {entries.map((entry) => (
        <div key={entry.path} {...itemProps(entry, selected, handlers, roving.tabIndexOf(entry.path))} className="wc-asset">
          <Thumb projectId={projectId} entry={entry}>
            <Mark path={entry.path} marks={marks} />
          </Thumb>
          <span className="wc-asset-name">{entry.name}</span>
          <span className="wc-asset-meta">{showFolder ? splitPath(entry.path).folder : sizeOf(entry)}</span>
        </div>
      ))}
    </div>
  )
}

function sizeOf(entry: ListingEntry): string {
  if (entry.kind === 'dir') return entry.items === null ? '' : itemsLabel(entry.items)
  return entry.size === null ? '' : formatSize(entry.size)
}

function itemProps(entry: ListingEntry, selected: ReadonlySet<string>, handlers: TileHandlers, tabIndex: 0 | -1) {
  const openMenuAt = (element: HTMLElement) => {
    const box = element.getBoundingClientRect()
    handlers.onMenu(entry, box.left + 8, box.bottom, element)
  }
  return {
    role: 'option',
    'aria-selected': selected.has(entry.path),
    'data-testid': `file-tile-${entry.path}`,
    tabIndex,
    [ROVING_ATTR]: entry.path,
    title: entry.path,
    draggable: entry.kind === 'file',
    onDragStart: (event: DragEvent<HTMLElement>) => {
      event.dataTransfer.setData(FILE_DRAG_TYPE, entry.path)
      event.dataTransfer.effectAllowed = 'copy'
    },
    onClick: (event: MouseEvent<HTMLElement>) => handlers.onSelect(entry.path, event.shiftKey || event.metaKey || event.ctrlKey),
    onDoubleClick: () => handlers.onOpen(entry),
    onContextMenu: (event: MouseEvent<HTMLElement>) => {
      event.preventDefault()
      handlers.onSelect(entry.path, false)
      handlers.onMenu(entry, event.clientX, event.clientY, event.currentTarget)
    },
    onKeyDown: (event: KeyboardEvent<HTMLElement>) => {
      if (event.key === 'Enter') {
        event.preventDefault()
        handlers.onOpen(entry)
      } else if (event.key === ' ') {
        event.preventDefault()
        handlers.onSelect(entry.path, event.shiftKey || event.metaKey || event.ctrlKey)
      } else if (event.key === 'ContextMenu' || (event.key === 'F10' && event.shiftKey)) {
        event.preventDefault()
        openMenuAt(event.currentTarget)
      }
    },
  } as const
}

function Mark({ path, marks }: { path: string; marks: Marks }) {
  if (marks.notOnCanvas.has(path)) return <span className="wc-mark input" title="Not on canvas" role="img" aria-label="Not on canvas" />
  if (marks.notDeclared.has(path)) return <span className="wc-mark output" title="Not declared" role="img" aria-label="Not declared" />
  return null
}

type GlyphKind = 'folder' | 'code' | 'sheet' | 'text' | 'image' | 'file'

function glyphOf(extension: string): GlyphKind {
  if (extension === 'py' || extension === 'json') return 'code'
  if (extension === 'csv' || extension === 'xlsx') return 'sheet'
  if (extension === 'md' || extension === 'txt' || extension === 'pdf') return 'text'
  if (['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg'].includes(extension)) return 'image'
  return 'file'
}

/** One icon for a kind of entry. A component with a fixed list of icons,
 *  not an icon picked into a variable during a render. */
function Glyph({ kind }: { kind: GlyphKind }) {
  const props = { className: 'wc-icon', 'aria-hidden': true, strokeWidth: 1.5 } as const
  switch (kind) {
    case 'folder':
      return <Folder {...props} />
    case 'code':
      return <FileCode {...props} />
    case 'sheet':
      return <FileSpreadsheet {...props} />
    case 'text':
      return <FileText {...props} />
    case 'image':
      return <ImageIcon {...props} />
    case 'file':
      return <FileIcon {...props} />
  }
}

function EntryIcon({ entry }: { entry: ListingEntry }) {
  return <Glyph kind={entry.kind === 'dir' ? 'folder' : glyphOf(extensionOf(entry.name))} />
}

function Thumb({ projectId, entry, children }: { projectId: string; entry: ListingEntry; children: ReactNode }) {
  if (entry.kind === 'dir') {
    return (
      <div className="wc-thumb folder">
        <Glyph kind="folder" />
        {children}
      </div>
    )
  }
  const extension = extensionOf(entry.name)
  const chip = extension ? <span className="wc-ext">{extension.toUpperCase()}</span> : null
  if (isImagePath(entry.path) && entry.size !== null && entry.size <= THUMBNAIL_MAX_BYTES && entry.modified_at) {
    return (
      <div className="wc-thumb">
        <img src={api.rawUrl(projectId, entry.path, entry.modified_at)} alt="" loading="lazy" />
        {chip}
        {children}
      </div>
    )
  }
  if (TEXT_EXTENSIONS.has(extension) && entry.modified_at) {
    return (
      <TextThumb projectId={projectId} entry={entry} extension={extension}>
        {chip}
        {children}
      </TextThumb>
    )
  }
  return (
    <div className="wc-thumb">
      <Glyph kind={glyphOf(extension)} />
      {chip}
      {children}
    </div>
  )
}

function lineClass(extension: string, line: string): string | undefined {
  if (extension === 'py') {
    if (/^\s*#/.test(line)) return 'syn-comment'
    if (/^\s*(def|class|import|from)\b/.test(line)) return 'syn-keyword'
  }
  if (extension === 'md' && /^#/.test(line)) return 'syn-keyword'
  return undefined
}

function TextThumb({
  projectId,
  entry,
  extension,
  children,
}: {
  projectId: string
  entry: ListingEntry
  extension: string
  children: ReactNode
}) {
  const ref = useRef<HTMLDivElement>(null)
  const text = useTextHead(projectId, entry.path, entry.modified_at, ref)
  const lines = (text ?? '').split('\n').slice(0, 12)
  return (
    <div className="wc-thumb wc-thumb-text" ref={ref}>
      <pre aria-hidden="true">
        {lines.map((line, index) => (
          <span key={index} className={lineClass(extension, line)}>
            {line}
            {'\n'}
          </span>
        ))}
      </pre>
      {children}
    </div>
  )
}

/** The first 2 KiB of a text file, read once the tile is in view. */
function useTextHead(projectId: string, path: string, version: string, ref: RefObject<HTMLElement | null>): string | null {
  const key = `${projectId}\n${path}\n${version}`
  const [loaded, setLoaded] = useState<{ key: string; text: string } | null>(null)
  useEffect(() => {
    if (heads.has(key)) return
    let cancelled = false
    const load = () =>
      api.readRange(projectId, path, 0, TEXT_HEAD_BYTES).then(
        (range) => {
          rememberHead(key, range.text)
          if (!cancelled) setLoaded({ key, text: range.text })
        },
        () => undefined,
      )
    const element = ref.current
    if (typeof IntersectionObserver === 'undefined' || !element) {
      void load()
      return () => {
        cancelled = true
      }
    }
    const observer = new IntersectionObserver((items) => {
      if (!items.some((item) => item.isIntersecting)) return
      observer.disconnect()
      void load()
    })
    observer.observe(element)
    return () => {
      cancelled = true
      observer.disconnect()
    }
  }, [key, projectId, path, ref])
  return heads.get(key) ?? (loaded?.key === key ? loaded.text : null)
}

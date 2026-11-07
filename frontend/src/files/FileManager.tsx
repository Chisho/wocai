import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type DragEvent, type RefObject } from 'react'
import { ChevronRight, LayoutGrid, List, Search, Upload } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ImportUpload, ListingEntry } from '../api/types'
import { SegmentedControl } from '../design/SegmentedControl'
import { LoadFailed } from '../shell/LoadFailed'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { focusFirstItem, onMenuKeyDown, useDismiss } from '../ui/menu'
import { OpenInVsCode } from '../vscode/OpenInVsCode'
import { splitPath } from '../windows/paths'
import { useOpenWindow } from '../windows/useOpenWindow'
import { FileImport } from './FileImport'
import { FileMenu, type MenuTarget } from './FileMenu'
import { canImportInto, crumbs, isScopeRoot, MARK_LABELS, SCOPE_LABELS, scopeOf } from './fileScopes'
import { useFilesStore } from './filesStore'
import { FileTiles, type Marks, type TilesHandle } from './FileTiles'
import { FileTree } from './FileTree'
import { hiddenNamesNote } from './hiddenNames'
import { checkImportCaps, collectDroppedFiles, filesToUploads, importedMessage } from './transfer'
import { LISTING_TRUNCATED_NOTE, useFolderListing } from './useFolderListing'
import { INDEX_TRUNCATED_NOTE, useScopeIndex } from './useScopeIndex'

const IMPORT_REFUSED = 'An import goes into files/, or into the workspace or workflow folder of an agent.'

type Filter = 'all' | 'marked'

const asEntries = (paths: string[]): ListingEntry[] =>
  paths.map((path) => ({ name: splitPath(path).name, path, kind: 'file', size: null, modified_at: '', items: null }))

/**
 * The Files panel (SPEC §4, FileManager.md): the folder tree in two
 * scopes, and the current folder as tiles or as a list. It shows the
 * server's listing and marks; it keeps no file state of its own.
 */
export function FileManager({ projectId }: { projectId: string }) {
  const folder = useFilesStore((s) => s.folder)
  const view = useFilesStore((s) => s.view)
  const setView = useFilesStore((s) => s.setView)
  const openFolder = useFilesStore((s) => s.openFolder)
  const notOnCanvas = useCanvasStore((s) => s.notOnCanvas)
  const agentsNotOnCanvas = useCanvasStore((s) => s.agentsNotOnCanvas)
  const notDeclared = useCanvasStore((s) => s.notDeclared)
  const notOnCanvasHidden = useCanvasStore((s) => s.notOnCanvasHidden)
  const notDeclaredHidden = useCanvasStore((s) => s.notDeclaredHidden)
  const agentsNotOnCanvasHidden = useCanvasStore((s) => s.agentsNotOnCanvasHidden)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const openWindow = useOpenWindow()
  const scope = scopeOf(folder) ?? 'inputs'
  const [filter, setFilter] = useState<Filter>('all')
  // The filter "marked" means one thing in Inputs and another in Workflow:
  // a change of scope sets it back to "All".
  const [filterScope, setFilterScope] = useState(scope)
  if (filterScope !== scope) {
    setFilterScope(scope)
    setFilter('all')
  }
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState<ReadonlySet<string>>(() => new Set())
  const [menu, setMenu] = useState<MenuTarget | null>(null)
  const [sheetOpen, setSheetOpen] = useState(false)
  const [dropCount, setDropCount] = useState<number | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const menuOpener = useRef<HTMLElement | null>(null)
  const importButton = useRef<HTMLButtonElement>(null)
  const tiles = useRef<TilesHandle>(null)
  const emptyNote = useRef<HTMLParagraphElement>(null)
  const panel = useRef<HTMLElement>(null)
  // The tiles next to the one whose menu is open, read when the menu opens.
  const menuNeighbors = useRef<{ path: string; neighbors: string[] } | null>(null)
  // A tile was deleted: where the focus goes once the listing no longer has it.
  const afterDelete = useRef<{ folder: string; path: string; neighbors: string[] } | null>(null)

  const listing = useFolderListing(projectId, folder)
  const searching = query.trim() !== ''
  const index = useScopeIndex(projectId, scope, searching)
  const importable = canImportInto(folder)

  // An agent folder has the mark on its tile in the listing of `agents`. It
  // is not in the "marked" list: that list is of files.
  const marks = useMemo<Marks>(
    () => ({
      notOnCanvas: new Set([...notOnCanvas, ...agentsNotOnCanvas.map((name) => `agents/${name}`)]),
      notDeclared: new Set(notDeclared),
    }),
    [notOnCanvas, agentsNotOnCanvas, notDeclared],
  )
  const marked = useMemo(
    () => (scope === 'inputs' ? notOnCanvas : notDeclared.filter((path) => scopeOf(path) === 'workflow')),
    [scope, notOnCanvas, notDeclared],
  )
  // SPEC §12: the names the app cannot use are not listed; the list says how
  // many. The folder view counts its own folder; a "marked" list, its scope.
  const hiddenNote = hiddenNamesNote(
    filter === 'marked'
      ? scope === 'inputs'
        ? notOnCanvasHidden
        : notDeclaredHidden + agentsNotOnCanvasHidden
      : searching
        ? 0
        : (listing.listing?.hidden ?? 0),
  )

  // The folder went away (a deleted run, a moved file): go up to the
  // nearest folder that exists. The listing of the parent answers next.
  useEffect(() => {
    if (listing.missing && !isScopeRoot(folder)) openFolder(splitPath(folder).folder)
  }, [listing.missing, folder, openFolder])

  const entries = useMemo<ListingEntry[] | null>(() => {
    if (searching) {
      if (index.paths === null) return null
      const needle = query.trim().toLowerCase()
      const markedSet = new Set(marked)
      const hits = index.paths.filter((path) => path.toLowerCase().includes(needle))
      return asEntries(filter === 'marked' ? hits.filter((path) => markedSet.has(path)) : hits)
    }
    if (filter === 'marked') return asEntries(marked)
    if (listing.missing) return []
    return listing.listing?.entries ?? null
  }, [searching, index.paths, query, filter, marked, listing.missing, listing.listing])

  // The focus of a deleted tile goes to the next tile, else the previous one,
  // else the list (or the note that the folder is empty) -- but only when
  // the focus is lost (on the page body) or still in this panel: a user who
  // moved elsewhere keeps the focus there.
  const moveFocusOff = (left: ListingEntry[], neighbors: string[]) => {
    const active = document.activeElement
    if (active && active !== document.body && !panel.current?.contains(active)) return
    if (left.length === 0) emptyNote.current?.focus()
    else if (!neighbors.some((path) => tiles.current?.focusTile(path))) tiles.current?.focusList()
  }

  const latest = useRef<ListingEntry[] | null>(null)
  useEffect(() => {
    latest.current = entries
    const pending = afterDelete.current
    if (!pending || entries === null) return
    if (pending.folder !== folder) {
      afterDelete.current = null
      return
    }
    if (entries.some((candidate) => candidate.path === pending.path)) return
    afterDelete.current = null
    moveFocusOff(entries, pending.neighbors)
  }, [entries, folder])

  const onDeleted = (path: string) => {
    const neighbors = menuNeighbors.current?.path === path ? menuNeighbors.current.neighbors : []
    const now = latest.current
    // The listing may already lack the tile (its file event came first).
    if (now !== null && !now.some((candidate) => candidate.path === path)) moveFocusOff(now, neighbors)
    else afterDelete.current = { folder, path, neighbors }
  }

  const importUploads = (uploads: ImportUpload[]) => {
    const refusal = checkImportCaps(uploads)
    if (refusal) {
      pushToast({ kind: 'error', message: refusal })
      return
    }
    api
      .importFiles(projectId, uploads, { into: folder })
      .then((res) => {
        replaceFromServer(res.project)
        pushToast({ kind: 'info', message: importedMessage(uploads.length, folder, res.renamed) })
        listing.reload()
      })
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  const onPicked = (event: ChangeEvent<HTMLInputElement>) => {
    const files = event.target.files
    if (files && files.length > 0) importUploads(filesToUploads(Array.from(files)))
    event.target.value = ''
  }

  const carriesFiles = (event: DragEvent<HTMLElement>) => event.dataTransfer.types.includes('Files')

  const onDragOver = (event: DragEvent<HTMLElement>) => {
    if (!carriesFiles(event)) return
    event.preventDefault()
    if (!importable) {
      event.dataTransfer.dropEffect = 'none'
      return
    }
    event.dataTransfer.dropEffect = 'copy'
    setDropCount(event.dataTransfer.items.length)
  }

  const onDragLeave = (event: DragEvent<HTMLElement>) => {
    if (event.currentTarget.contains(event.relatedTarget as Node | null)) return
    setDropCount(null)
  }

  const onDrop = (event: DragEvent<HTMLElement>) => {
    if (!carriesFiles(event)) return
    event.preventDefault()
    setDropCount(null)
    if (!importable) {
      pushToast({ kind: 'error', message: IMPORT_REFUSED })
      return
    }
    collectDroppedFiles(event.dataTransfer)
      .then(importUploads)
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  const handlers = {
    onSelect: (path: string, additive: boolean) =>
      setSelected((current) => {
        if (!additive) return new Set([path])
        const next = new Set(current)
        if (next.has(path)) next.delete(path)
        else next.add(path)
        return next
      }),
    onOpen: (entry: ListingEntry) => {
      if (entry.kind === 'dir') {
        setQuery('')
        openFolder(entry.path)
      } else {
        openWindow(entry.path)
      }
    },
    onMenu: (entry: ListingEntry, x: number, y: number, opener: HTMLElement) => {
      menuOpener.current = opener
      const at = entries?.findIndex((candidate) => candidate.path === entry.path) ?? -1
      const around = at < 0 || !entries ? [] : [entries[at + 1], entries[at - 1]]
      menuNeighbors.current = { path: entry.path, neighbors: around.filter((candidate) => candidate !== undefined).map((candidate) => candidate.path) }
      setMenu({ path: entry.path, kind: entry.kind, x, y })
    },
  }

  const closeMenu = useCallback((restoreFocus: boolean) => {
    setMenu(null)
    if (restoreFocus) menuOpener.current?.focus()
  }, [])

  // The sheet is gone first, then the focus goes back: its own effects must
  // not take the focus again.
  const importFocus = useRef(false)
  const closeSheet = () => {
    importFocus.current = true
    setSheetOpen(false)
  }
  useEffect(() => {
    if (sheetOpen || !importFocus.current) return
    importFocus.current = false
    importButton.current?.focus()
  }, [sheetOpen])

  const emptyText = searching
    ? 'No file matches.'
    : filter === 'marked'
      ? scope === 'inputs'
        ? 'Each file is on the canvas.'
        : 'Each file is declared.'
      : 'This folder is empty.'

  return (
    <section className="wc-files" aria-label="Files" data-testid="files-panel" ref={panel}>
      <FileTree projectId={projectId} folder={folder} current={listing} onOpenFolder={openFolder} />
      <div className="wc-files-main" onDragEnter={onDragOver} onDragOver={onDragOver} onDragLeave={onDragLeave} onDrop={onDrop}>
        <div className="wc-files-bar">
          <nav className="wc-crumbs" aria-label="Folder" title={folder}>
            {crumbs(folder).map((crumb, position, all) => (
              <span key={crumb.path} className="wc-crumb">
                {position > 0 && <ChevronRight className="wc-icon" aria-hidden="true" strokeWidth={1.5} />}
                {position === all.length - 1 ? (
                  <b aria-current="page">{crumb.name}</b>
                ) : (
                  <button type="button" className="wc-crumb-link" onClick={() => openFolder(crumb.path)}>
                    {crumb.name}
                  </button>
                )}
              </span>
            ))}
          </nav>
          <label className="wc-search">
            <Search className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            <input
              type="search"
              className="wc-field"
              placeholder={`Search ${SCOPE_LABELS[scope]}`}
              aria-label={`Search ${SCOPE_LABELS[scope]}`}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <SegmentedControl<Filter>
            label="Filter"
            value={filter}
            options={[
              { value: 'all', label: 'All' },
              { value: 'marked', label: MARK_LABELS[scope] },
            ]}
            onChange={setFilter}
          />
          <SegmentedControl
            label="View"
            value={view}
            options={[
              { value: 'grid', label: <LayoutGrid className="wc-icon sm" aria-hidden="true" strokeWidth={1.5} />, title: 'Grid' },
              { value: 'list', label: <List className="wc-icon sm" aria-hidden="true" strokeWidth={1.5} />, title: 'List' },
            ]}
            onChange={setView}
          />
          <ImportButton buttonRef={importButton} disabled={!importable} onComputer={() => fileInputRef.current?.click()} onProject={() => setSheetOpen(true)} />
          <OpenInVsCode projectId={projectId} relpath={folder} label="Open in VS Code" />
          <input ref={fileInputRef} type="file" multiple hidden aria-label="Import files from this computer" onChange={onPicked} />
        </div>
        {entries === null ? (
          searching && index.failed ? (
            <LoadFailed what="the search" onRetry={index.reload} />
          ) : !searching && listing.failed ? (
            <LoadFailed what="this folder" onRetry={listing.reload} />
          ) : (
            <p className="wc-files-empty">Loading…</p>
          )
        ) : entries.length === 0 ? (
          <p className="wc-files-empty" ref={emptyNote} tabIndex={-1}>
            {emptyText}
          </p>
        ) : (
          <FileTiles
            projectId={projectId}
            entries={entries}
            view={view}
            marks={marks}
            selected={selected}
            showFolder={searching || filter === 'marked'}
            handlers={handlers}
            ref={tiles}
          />
        )}
        {searching && index.truncated && (
          <p className="wc-menu-label">{INDEX_TRUNCATED_NOTE}</p>
        )}
        {!searching && filter === 'all' && listing.listing?.truncated && (
          <p className="wc-menu-label">{LISTING_TRUNCATED_NOTE}</p>
        )}
        {hiddenNote !== null && (
          <p className="wc-menu-label" data-testid="files-hidden-note">
            {hiddenNote}
          </p>
        )}
        {dropCount !== null && (
          <div className="wc-dropzone" role="status">
            <Upload className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
            {`Drop to import into ${folder}/`}
            <span>{`${dropCount} item${dropCount === 1 ? '' : 's'}`}</span>
          </div>
        )}
      </div>
      {menu && <FileMenu projectId={projectId} target={menu} onClose={closeMenu} onDeleted={onDeleted} />}
      {sheetOpen && <FileImport projectId={projectId} folder={folder} onClose={closeSheet} />}
    </section>
  )
}

function ImportButton({
  buttonRef,
  disabled,
  onComputer,
  onProject,
}: {
  /** The panel keeps the button: it gets the focus back when the sheet closes. */
  buttonRef: RefObject<HTMLButtonElement | null>
  disabled: boolean
  onComputer: () => void
  onProject: () => void
}) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const close = useCallback(() => setOpen(false), [])
  useDismiss(rootRef, open, close)
  useEffect(() => {
    if (open) focusFirstItem(menuRef.current)
  }, [open])

  const choose = (action: () => void) => {
    setOpen(false)
    action()
  }

  return (
    <div className="wc-menu-anchor" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="wc-btn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-disabled={disabled ? 'true' : undefined}
        title={disabled ? IMPORT_REFUSED : 'Import files into this folder'}
        onClick={() => {
          if (!disabled) setOpen((value) => !value)
        }}
      >
        <Upload className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
        Import
      </button>
      {open && (
        <div
          ref={menuRef}
          className="wc-menu wc-float wc-menu-below"
          role="menu"
          aria-label="Import"
          onKeyDown={(event) =>
            onMenuKeyDown(event, menuRef.current, (restore) => {
              setOpen(false)
              if (restore) buttonRef.current?.focus()
            })
          }
        >
          <button type="button" role="menuitem" className="wc-menu-item" onClick={() => choose(onComputer)}>
            From this computer…
          </button>
          <button type="button" role="menuitem" className="wc-menu-item" onClick={() => choose(onProject)}>
            From another project…
          </button>
        </div>
      )}
    </div>
  )
}

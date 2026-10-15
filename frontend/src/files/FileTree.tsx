import { useState } from 'react'
import { ChevronDown, ChevronRight, Folder } from 'lucide-react'

import { SCOPE_LABELS, scopeRoots } from './fileScopes'
import { useFolderListing, type FolderState } from './useFolderListing'

/** `open` and every folder above `folder`. */
function withAncestors(open: ReadonlySet<string>, folder: string): ReadonlySet<string> {
  const next = new Set(open)
  for (let slash = folder.indexOf('/'); slash > 0; slash = folder.indexOf('/', slash + 1)) next.add(folder.slice(0, slash))
  return next
}

/**
 * The folder tree on the left of the Files panel (FileManager.md): the
 * Inputs scope, a separator, the Workflow scope. A folder shows its
 * sub-folders when it is open. The way to the current folder opens when the
 * current folder changes; after that, the user's Close wins. The current
 * folder is read by the panel, which hands its listing over: it is read
 * once. A node of the tree reads again after a change at any depth under it:
 * a new agent or folder arrives as a file event, never as a folder event.
 */
export function FileTree({
  projectId,
  folder,
  current,
  onOpenFolder,
}: {
  projectId: string
  folder: string
  /** The listing of `folder`, read by the panel. */
  current: FolderState
  onOpenFolder: (folder: string) => void
}) {
  const [open, setOpen] = useState<ReadonlySet<string>>(() => withAncestors(new Set(['files', 'agents']), folder))
  const [openedFor, setOpenedFor] = useState(folder)
  // Adjusted during render, React's pattern for state that follows a prop.
  if (openedFor !== folder) {
    setOpenedFor(folder)
    setOpen(withAncestors(open, folder))
  }
  const toggle = (path: string) =>
    setOpen((current) => {
      const next = new Set(current)
      if (next.has(path)) next.delete(path)
      else next.add(path)
      return next
    })
  const node = (path: string) => (
    <TreeNode
      key={path}
      projectId={projectId}
      path={path}
      depth={0}
      current={folder}
      currentListing={current}
      isOpen={(candidate) => open.has(candidate)}
      onToggle={toggle}
      onOpenFolder={onOpenFolder}
    />
  )
  return (
    <nav className="wc-files-tree" aria-label="Folders">
      <div className="wc-tree-label">{SCOPE_LABELS.inputs}</div>
      <ul>{scopeRoots.inputs.map(node)}</ul>
      <div className="wc-tree-sep" role="separator" />
      <div className="wc-tree-label">{SCOPE_LABELS.workflow}</div>
      <ul>{scopeRoots.workflow.map(node)}</ul>
    </nav>
  )
}

interface TreeProps {
  projectId: string
  path: string
  depth: number
  current: string
  currentListing: FolderState
  isOpen: (path: string) => boolean
  onToggle: (path: string) => void
  onOpenFolder: (folder: string) => void
}

function TreeNode(props: TreeProps) {
  const { path, depth, current, isOpen, onToggle, onOpenFolder } = props
  const expanded = isOpen(path)
  const name = path.slice(path.lastIndexOf('/') + 1)
  const Chevron = expanded ? ChevronDown : ChevronRight
  return (
    <li>
      <div className="wc-list-row wc-tree-row" aria-current={current === path ? 'true' : undefined} style={{ paddingLeft: 4 + depth * 12 }}>
        <button
          type="button"
          className="wc-tree-toggle"
          aria-expanded={expanded}
          aria-label={`${expanded ? 'Close' : 'Open'} the folder ${name}`}
          title={`${expanded ? 'Close' : 'Open'} the folder ${name}`}
          onClick={() => onToggle(path)}
        >
          <Chevron className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
        </button>
        <button type="button" className="wc-tree-name" title={path} onClick={() => onOpenFolder(path)}>
          <Folder className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
          <span>{name}</span>
        </button>
      </div>
      {expanded && <TreeChildren {...props} />}
    </li>
  )
}

/** The children of the current folder come from the panel's own read. */
function TreeChildren(props: TreeProps) {
  return props.path === props.current ? <Children {...props} listing={props.currentListing} /> : <OwnChildren {...props} />
}

function OwnChildren(props: TreeProps) {
  return <Children {...props} listing={useFolderListing(props.projectId, props.path, false)} />
}

function Children(props: TreeProps & { listing: FolderState }) {
  const folders = props.listing.listing?.entries.filter((entry) => entry.kind === 'dir') ?? []
  if (folders.length === 0) return null
  return (
    <ul>
      {folders.map((entry) => (
        <TreeNode key={entry.path} {...props} path={entry.path} depth={props.depth + 1} />
      ))}
    </ul>
  )
}

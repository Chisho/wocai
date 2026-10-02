import { useEffect, useMemo, useRef, useState } from 'react'
import { Check } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { onDialogKeyDown } from '../ui/dialog'
import { LoadFailed } from '../shell/LoadFailed'
import { splitPath } from '../windows/paths'
import { canImportInto, isImportSource } from './fileScopes'
import { importedMessage } from './transfer'
import { INDEX_TRUNCATED_NOTE, readRootIndexes } from './useScopeIndex'

const SHOWN_LIMIT = 500

/**
 * Import > From another project (FileImport.md): the other projects of the
 * user on the left, the files of the chosen one on the right, with check
 * marks, and the target folder. One import is one history entry. An import
 * copies; the source project does not change.
 */
export function FileImport({ projectId, folder, onClose }: { projectId: string; folder: string; onClose: () => void }) {
  const pushToast = useToastStore((s) => s.push)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const [projects, setProjects] = useState<string[] | null>(null)
  const [source, setSource] = useState<string | null>(null)
  const [checked, setChecked] = useState<ReadonlySet<string>>(() => new Set())
  const [into, setInto] = useState(() => (canImportInto(folder) ? folder : 'files'))
  const [busy, setBusy] = useState(false)
  const dialogRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let cancelled = false
    api.listProjects().then(
      (listing) => {
        if (!cancelled) setProjects(listing.projects.map((project) => project.id).filter((id) => id !== projectId))
      },
      (failure: unknown) => {
        if (cancelled) return
        pushToast({ kind: 'error', message: errorMessage(failure) })
        setProjects([])
      },
    )
    return () => {
      cancelled = true
    }
  }, [projectId, pushToast])

  useEffect(() => {
    dialogRef.current?.querySelector<HTMLElement>('button')?.focus()
  }, [projects])

  const targets = canImportInto(folder) && folder !== 'files' ? ['files', folder] : ['files']

  const pick = (id: string) => {
    setSource(id)
    setChecked(new Set())
  }

  const toggle = (path: string) =>
    setChecked((current) => {
      const next = new Set(current)
      if (next.has(path)) next.delete(path)
      else next.add(path)
      return next
    })

  const submit = () => {
    if (!source || checked.size === 0) return
    setBusy(true)
    const count = checked.size
    api
      .importFromProject(projectId, { source, paths: [...checked], into })
      .then((res) => {
        replaceFromServer(res.project)
        pushToast({ kind: 'info', message: importedMessage(count, into, res.renamed) })
        onClose()
      })
      .catch((failure) => {
        pushToast({ kind: 'error', message: errorMessage(failure) })
        setBusy(false)
      })
  }

  return (
    <div className="wc-scrim wc-import-scrim">
      <div
        ref={dialogRef}
        className="wc-dialog wc-float wc-import"
        role="dialog"
        aria-modal="true"
        aria-labelledby="file-import-title"
        onKeyDown={(event) => onDialogKeyDown(event, dialogRef.current, onClose)}
      >
        <h2 id="file-import-title">Import from another project</h2>
        <p>The files are copied. The other project does not change. Undo removes the copies.</p>
        <div className="wc-import-body">
          <ul className="wc-list wc-import-projects" aria-label="Projects">
            {projects === null && <li className="wc-menu-label">Loading…</li>}
            {projects?.length === 0 && <li className="wc-menu-label">You have no other project.</li>}
            {projects?.map((id) => (
              <li key={id}>
                <button type="button" className="wc-list-row wc-import-project" aria-current={id === source ? 'true' : undefined} onClick={() => pick(id)}>
                  {id}
                </button>
              </li>
            ))}
          </ul>
          {source ? (
            <SourceFiles key={source} source={source} checked={checked} onToggle={toggle} />
          ) : (
            <p className="wc-files-empty">Choose a project.</p>
          )}
        </div>
        <div className="wc-actions">
          <label className="wc-import-into">
            <span>Into</span>
            <select className="wc-field" aria-label="Into" value={into} onChange={(event) => setInto(event.target.value)}>
              {targets.map((path) => (
                <option key={path} value={path}>
                  {path}/
                </option>
              ))}
            </select>
          </label>
          <span className="wc-spacer" />
          <button type="button" className="wc-btn lg" onClick={onClose}>
            Cancel
          </button>
          <button type="button" className="wc-btn lg primary" disabled={busy || checked.size === 0} onClick={submit}>
            {`Import ${checked.size} file${checked.size === 1 ? '' : 's'}`}
          </button>
        </div>
      </div>
    </div>
  )
}

/** The importable files of one project, keyed by the project at the call
 *  site, so a new project starts with an empty list (no reset in an effect). */
function SourceFiles({
  source,
  checked,
  onToggle,
}: {
  source: string
  checked: ReadonlySet<string>
  onToggle: (path: string) => void
}) {
  const pushToast = useToastStore((s) => s.push)
  const [listing, setListing] = useState<{ paths: string[]; truncated: boolean } | 'failed' | null>(null)
  const [retry, setRetry] = useState(0)
  const [filter, setFilter] = useState('')

  useEffect(() => {
    let cancelled = false
    readRootIndexes(source, ['files', 'agents']).then(
      (index) => {
        if (!cancelled) setListing({ paths: index.paths.filter(isImportSource), truncated: index.truncated })
      },
      (failure: unknown) => {
        if (cancelled) return
        pushToast({ kind: 'error', message: errorMessage(failure) })
        setListing('failed')
      },
    )
    return () => {
      cancelled = true
    }
  }, [source, retry, pushToast])

  const paths = listing === null || listing === 'failed' ? null : listing.paths

  const shown = useMemo(() => {
    const needle = filter.trim().toLowerCase()
    return (paths ?? []).filter((path) => path.toLowerCase().includes(needle))
  }, [paths, filter])

  if (listing === 'failed') {
    return (
      <LoadFailed
        what={`the files of ${source}`}
        onRetry={() => {
          setListing(null)
          setRetry((value) => value + 1)
        }}
      />
    )
  }
  if (paths === null) return <p className="wc-files-empty">Loading…</p>
  return (
    <div className="wc-import-files">
      <input
        type="search"
        className="wc-field"
        placeholder="Filter"
        aria-label="Filter the files"
        value={filter}
        onChange={(event) => setFilter(event.target.value)}
      />
      {shown.length === 0 && <p className="wc-files-empty">No file to import.</p>}
      <div className="wc-tiles" role="group" aria-label={`Files of ${source}`}>
        {shown.slice(0, SHOWN_LIMIT).map((path) => {
          const { folder, name } = splitPath(path)
          const on = checked.has(path)
          return (
            <button key={path} type="button" role="checkbox" aria-checked={on} className="wc-asset" title={path} onClick={() => onToggle(path)}>
              <span className="wc-thumb">
                <span className={`wc-check-badge${on ? ' on' : ''}`} aria-hidden="true">
                  {on && <Check className="wc-icon" strokeWidth={1.5} />}
                </span>
              </span>
              <span className="wc-asset-name">{name}</span>
              <span className="wc-asset-meta">{folder}</span>
            </button>
          )
        })}
      </div>
      {listing !== null && listing.truncated && <p className="wc-menu-label">{INDEX_TRUNCATED_NOTE}</p>}
      {shown.length > SHOWN_LIMIT && (
        <p className="wc-menu-label">{`The list shows ${SHOWN_LIMIT} of ${shown.length} files. Filter it to see the others.`}</p>
      )}
    </div>
  )
}

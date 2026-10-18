import { useCallback, useEffect, useMemo, useState } from 'react'
import { Folder, Pencil, Pin, Settings, Trash2 } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { byNewestChange, pinnedProjects, useProjectsStore } from '../store/projectsStore'
import { useToastStore } from '../store/toastStore'
import { useUserStore } from '../store/userStore'
import { formatWhen } from '../time'
import { useNow } from '../useNow'
import { ExportProjectButton } from './ExportProject'
import { ImportProjectButton } from './ImportProject'
import { statusLine, statusTextTone, statusTone } from './status'

/**
 * The first screen after setup (SPEC §4, ProjectPicker.md): create a
 * project; the pinned projects with their live status and Unpin; all other
 * projects, newest change first, with Pin. Settings and the account slot
 * are in the top right (the account slot is empty: Wocai has one user and
 * no sign-in, R24). Pins are
 * the user's settings on the server, never part of a project.
 */
export function ProjectPicker({ onOpen, onOpenSettings }: { onOpen: (id: string) => void; onOpenSettings: () => void }) {
  const projects = useProjectsStore((s) => s.projects)
  const loaded = useProjectsStore((s) => s.loaded)
  const load = useProjectsStore((s) => s.load)
  const pins = useUserStore((s) => s.settings?.pins)
  const userLoaded = useUserStore((s) => s.settings !== null)
  const assistantModel = useUserStore((s) => s.settings?.assistant_model ?? null)
  const pin = useUserStore((s) => s.pin)
  const unpin = useUserStore((s) => s.unpin)
  const reloadUser = useUserStore((s) => s.load)
  const pushToast = useToastStore((s) => s.push)
  const [name, setName] = useState('')
  const now = new Date(useNow(30_000))

  const fail = useCallback((failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }), [pushToast])

  useEffect(() => {
    load().catch(fail)
  }, [load, fail])

  const pinned = useMemo(() => pinnedProjects(projects, pins), [pins, projects])
  const others = useMemo(() => projects.filter((project) => !(pins ?? []).includes(project.id)).sort(byNewestChange), [pins, projects])

  const create = async () => {
    try {
      const { id } = await api.createProject(name.trim())
      setName('')
      await load()
      onOpen(id)
    } catch (failure) {
      fail(failure)
    }
  }

  // The server moves or drops the pins and the layouts of a renamed or
  // deleted project: the user's settings are read again after.
  const remove = async (id: string) => {
    if (!window.confirm(`Delete project "${id}" and its entire folder? This cannot be undone.`)) return
    try {
      await api.deleteProject(id)
      await Promise.all([load(), reloadUser()])
    } catch (failure) {
      fail(failure)
    }
  }

  const rename = async (id: string) => {
    const next = window.prompt(`Rename "${id}" to:`, id)?.trim()
    if (!next || next === id) return
    try {
      await api.renameProject(id, next)
      await Promise.all([load(), reloadUser()])
    } catch (failure) {
      fail(failure)
    }
  }

  const rowActions = (id: string) => (
    <>
      <button type="button" className="wc-icon-btn" aria-label={`Rename ${id}`} title="Rename" onClick={() => void rename(id)}>
        <Pencil className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      </button>
      <ExportProjectButton projectId={id} variant="row" />
      <button type="button" className="wc-icon-btn" aria-label={`Delete ${id}`} title="Delete" onClick={() => void remove(id)}>
        <Trash2 className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      </button>
    </>
  )

  return (
    <>
      <header className="wc-picker-top">
        <span className="wc-spacer" />
        <button type="button" className="wc-icon-btn" aria-label="Settings" title="Settings" onClick={() => onOpenSettings()}>
          <Settings className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
        </button>
        <div className="wc-account-slot" data-slot="account" />
      </header>
      <main className="wc-picker-column">
        <h1>Wocai</h1>
        {userLoaded && assistantModel === null && (
          <p className="wc-picker-hint">
            No Assistant model is chosen yet.{' '}
            <button type="button" className="link" onClick={() => onOpenSettings()}>
              Choose one in Settings
            </button>
          </p>
        )}
        <form
          className="wc-picker-new"
          onSubmit={(event) => {
            event.preventDefault()
            if (name.trim()) void create()
          }}
        >
          <input
            className="wc-field lg"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="New project name"
            aria-label="New project name"
          />
          <button type="submit" className="wc-btn lg primary" data-testid="project-create" disabled={!name.trim()}>
            Create project
          </button>
        </form>
        <div className="wc-picker-import">
          <ImportProjectButton onImported={onOpen} />
        </div>

        {pinned.length > 0 && (
          <section className="wc-picker-card" aria-labelledby="picker-pinned">
            <h2 id="picker-pinned" className="wc-picker-label">
              Pinned
            </h2>
            <ul className="wc-list">
              {pinned.map((project) => (
                <li key={project.id} className="wc-list-row wc-project-row">
                  <span className={`wc-dot ${statusTone(project.status)}`} aria-hidden="true" />
                  <button type="button" className="wc-project-open" onClick={() => onOpen(project.id)}>
                    {project.id}
                  </button>
                  <span className={`wc-meta wc-project-status ${statusTextTone(project.status)}`}>{statusLine(project.status, now)}</span>
                  <span className="wc-row-actions">{rowActions(project.id)}</span>
                  <button
                    type="button"
                    className="wc-icon-btn wc-pin-btn"
                    aria-pressed="true"
                    aria-label={`Unpin ${project.id}`}
                    title="Unpin"
                    onClick={() => unpin(project.id).catch(fail)}
                  >
                    <Pin className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section className="wc-picker-card" aria-labelledby="picker-all">
          <h2 id="picker-all" className="wc-picker-label">
            All projects
          </h2>
          {loaded && others.length === 0 && (
            <p className="wc-files-empty">{projects.length === 0 ? 'No projects yet. Create one above.' : 'Each project is pinned.'}</p>
          )}
          <ul className="wc-list">
            {others.map((project) => (
              <li key={project.id} className="wc-list-row wc-project-row">
                <Folder className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
                <button type="button" className="wc-project-open" onClick={() => onOpen(project.id)}>
                  {project.id}
                </button>
                <span className="wc-meta">{project.changed_at ? formatWhen(project.changed_at, now) : 'No changes yet'}</span>
                <span className="wc-row-actions">
                  {rowActions(project.id)}
                  <button
                    type="button"
                    className="wc-icon-btn wc-pin-btn"
                    aria-pressed="false"
                    aria-label={`Pin ${project.id}`}
                    title="Pin"
                    onClick={() => pin(project.id).catch(fail)}
                  >
                    <Pin className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
                  </button>
                </span>
              </li>
            ))}
          </ul>
        </section>
      </main>
    </>
  )
}

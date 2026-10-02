import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown } from 'lucide-react'

import type { ProjectSummary } from '../api/types'
import { ALL_PROJECTS_KEY, matchesKey } from '../shell/shortcuts'
import { useProjectsStore } from '../store/projectsStore'
import { useUserStore } from '../store/userStore'
import { focusFirstItem, onMenuKeyDown, useDismiss } from '../ui/menu'
import { useNow } from '../useNow'
import { statusLine, statusTextTone, statusTone } from './status'

/**
 * The project switcher (SPEC §4, ProjectSwitcher.md): the project name in
 * the toolbar opens a menu of the pinned projects with their live status,
 * and "All projects…". The open project has the check and does nothing.
 */
export function ProjectSwitcher({
  projectId,
  shortcut,
  onOpen,
  onAllProjects,
}: {
  projectId: string
  /** False while Settings or a dialog covers the shell. */
  shortcut: boolean
  onOpen: (id: string) => void
  onAllProjects: () => void
}) {
  const projects = useProjectsStore((s) => s.projects)
  const pins = useUserStore((s) => s.settings?.pins)
  const [open, setOpen] = useState(false)
  const now = new Date(useNow(30_000, open))
  const rootRef = useRef<HTMLDivElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const close = useCallback(() => setOpen(false), [])
  useDismiss(rootRef, open, close)
  useEffect(() => {
    if (open) focusFirstItem(menuRef.current)
  }, [open])

  useEffect(() => {
    if (!shortcut) return
    const onKey = (event: KeyboardEvent) => {
      if (!matchesKey(event, ALL_PROJECTS_KEY)) return
      event.preventDefault()
      setOpen(false)
      onAllProjects()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [shortcut, onAllProjects])

  const pinned = useMemo(
    () => (pins ?? []).map((id) => projects.find((project) => project.id === id)).filter((project): project is ProjectSummary => project !== undefined),
    [pins, projects],
  )

  const choose = (action: () => void) => {
    setOpen(false)
    action()
  }

  return (
    <div className="wc-menu-anchor" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="wc-project-btn"
        data-testid="project-switcher-button"
        aria-haspopup="menu"
        aria-expanded={open}
        title="Switch project"
        onClick={() => setOpen((value) => !value)}
        onKeyDown={(event) => {
          if (event.key !== 'ArrowDown') return
          event.preventDefault()
          setOpen(true)
        }}
      >
        <span>{projectId}</span>
        <ChevronDown className="wc-icon" aria-hidden="true" strokeWidth={1.5} />
      </button>
      {open && (
        <div
          ref={menuRef}
          className="wc-menu wc-float wc-switcher wc-menu-below-left"
          role="menu"
          aria-label="Projects"
          onKeyDown={(event) =>
            onMenuKeyDown(event, menuRef.current, (restore) => {
              setOpen(false)
              if (restore) buttonRef.current?.focus()
            })
          }
        >
          <div className="wc-menu-label">Pinned</div>
          {pinned.length === 0 && <p className="wc-switcher-empty">Pin projects in the project list to see them here.</p>}
          {pinned.map((project) => {
            const current = project.id === projectId
            return (
              <button
                key={project.id}
                type="button"
                role="menuitem"
                className="wc-menu-item"
                aria-current={current ? 'true' : undefined}
                onClick={() => choose(() => (current ? undefined : onOpen(project.id)))}
              >
                <span className="wc-check" aria-hidden="true">
                  {current && <Check className="wc-icon" strokeWidth={1.5} />}
                </span>
                <span className={`wc-dot ${statusTone(project.status)}`} aria-hidden="true" />
                <span className="wc-proj">
                  <span className="wc-proj-name">{project.id}</span>
                  <span className={`wc-proj-status ${statusTextTone(project.status)}`}>{statusLine(project.status, now)}</span>
                </span>
              </button>
            )
          })}
          <div className="wc-menu-sep" role="separator" />
          <button type="button" role="menuitem" className="wc-menu-item" onClick={() => choose(onAllProjects)}>
            All projects…
            <span className="wc-key">{ALL_PROJECTS_KEY.label}</span>
          </button>
        </div>
      )}
    </div>
  )
}

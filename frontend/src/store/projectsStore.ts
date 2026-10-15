import { create } from 'zustand'

import { api } from '../api/client'
import type { ProjectStatusPayload, ProjectSummary, WsEvent } from '../api/types'

/** The newest change first; a project with no change yet last. */
export function byNewestChange(a: ProjectSummary, b: ProjectSummary): number {
  if (a.changed_at === b.changed_at) return a.id < b.id ? -1 : 1
  if (a.changed_at === null) return 1
  if (b.changed_at === null) return -1
  return a.changed_at < b.changed_at ? 1 : -1
}

/** The projects the user pinned, in the order of the pins. A pin with no
 *  project (a project that is gone) is left out. */
export function pinnedProjects(projects: readonly ProjectSummary[], pins: readonly string[] | undefined): ProjectSummary[] {
  return (pins ?? []).flatMap((id) => projects.find((project) => project.id === id) ?? [])
}

interface ProjectsState {
  projects: ProjectSummary[]
  /** True once a list came from the server. */
  loaded: boolean
  load: () => Promise<void>
  apply: (event: WsEvent) => void
}

/**
 * The projects of the user with their status (R14), for the picker and the
 * switcher. `GET /projects` fills it; the `project.status` frames of the
 * user socket keep it live. The server is authoritative: a frame for a
 * project that the list does not have reads the list again.
 */
export const useProjectsStore = create<ProjectsState>((set, get) => ({
  projects: [],
  loaded: false,

  load: async () => {
    const listing = await api.listProjects()
    set({ projects: listing.projects, loaded: true })
  },

  apply: (event) => {
    if (event.type !== 'project.status') return
    const { project, status, changed_at } = event.payload as ProjectStatusPayload
    if (!get().projects.some((candidate) => candidate.id === project)) {
      get()
        .load()
        .catch(() => {
          // The socket's next open reads the list again.
        })
      return
    }
    set((state) => ({
      projects: state.projects.map((candidate) => (candidate.id === project ? { ...candidate, status, changed_at } : candidate)),
    }))
  },
}))

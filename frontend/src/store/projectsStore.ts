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

type StatusFrame = Pick<ProjectSummary, 'status' | 'changed_at'>

// One list request at a time. A request that comes while one is in flight
// does not join it: the answer of that one was read before the caller's own
// change (a create, a delete). It gets `queued`, one request that starts when
// the one in flight has ended (`startQueued`), and ends with the result of
// that request. All requests that come during a flight share it. A status
// frame that arrives while a request is in flight is kept in `framed`: the
// answer was read before it, so the answer must not overwrite it, unless the
// answer is newer.
let inflight: Promise<void> | null = null
let queued: Promise<void> | null = null
let startQueued: (() => void) | null = null
let framed = new Map<string, StatusFrame>()

/** The frame to keep over a listed project: not an older one. */
function newerOf(listed: ProjectSummary): ProjectSummary {
  const frame = framed.get(listed.id)
  if (!frame) return listed
  if (frame.changed_at !== null && listed.changed_at !== null && frame.changed_at < listed.changed_at) return listed
  return { ...listed, ...frame }
}

/**
 * The projects of the user with their status (R14), for the picker and the
 * switcher. `GET /projects` fills it; the `project.status` frames of the
 * user socket keep it live. The server is authoritative: a frame for a
 * project that the list does not have reads the list again.
 */
export const useProjectsStore = create<ProjectsState>((set, get) => {
  function request(): Promise<void> {
    framed = new Map()
    const started = new Promise<{ projects: ProjectSummary[] }>((resolve) => resolve(api.listProjects()))
    const ended = started
      .then((listing) => {
        set({ projects: listing.projects.map(newerOf), loaded: true })
      })
      .finally(() => {
        inflight = null
        startQueued?.()
      })
    inflight = ended
    return ended
  }

  return {
    projects: [],
    loaded: false,

    load: async () => {
      if (inflight) {
        queued ??= new Promise<void>((resolve, reject) => {
          startQueued = () => {
            queued = null
            startQueued = null
            request().then(resolve, reject)
          }
        })
        return queued
      }
      return request()
    },

    apply: (event) => {
      if (event.type !== 'project.status') return
      const { project, status, changed_at } = event.payload as ProjectStatusPayload
      if (inflight) framed.set(project, { status, changed_at })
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
  }
})

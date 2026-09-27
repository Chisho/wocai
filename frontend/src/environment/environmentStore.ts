import { create } from 'zustand'

import { api } from '../api/client'
import type { EnvironmentView } from '../api/types'

/** The live log keeps this many lines per project, the newest. */
export const MAX_LINES = 2000

/**
 * The project environment as the server last said it (Phase 8C), and the
 * lines of the live sync's log. The server is authoritative: a view is
 * replaced, never merged. It comes from `GET /environment` (the panel's
 * mount, every socket open), from the answer to a Sync or a Delete, and
 * from each `environment.changed` frame.
 *
 * The lines come only from `environment.line` frames. They stay after the
 * sync ends, so a user can read them; they are cleared when the next sync
 * starts (the view changes to `syncing`).
 */
interface EnvironmentState {
  views: Record<string, EnvironmentView>
  lines: Record<string, string[]>
  load: (project: string) => Promise<void>
  sync: (project: string, update: boolean) => Promise<void>
  deleteLog: (project: string, name: string) => Promise<void>
  applyView: (view: EnvironmentView) => void
  appendLine: (project: string, line: string) => void
  /** Drops the view and the lines of `project` (a project is opened
   *  again): the panel shows "Loading…" until the server answers. */
  forget: (project: string) => void
}

export const useEnvironmentStore = create<EnvironmentState>((set, get) => {
  // An HTTP answer is older than a frame that came while the request was
  // out: a fast sync can end, and its last `environment.changed` frame
  // land, before the `syncing` answer to the Sync press does (the BUG-023
  // race of runs). So an answer is applied only when nothing changed the
  // project's view meanwhile; the frame is the truth then.
  const answer = async (project: string, call: Promise<EnvironmentView>) => {
    const before = get().views[project]
    const view = await call
    if (get().views[project] === before) get().applyView(view)
  }

  return {
    views: {},
    lines: {},

    // A failed call throws to the caller, which shows it. The store keeps
    // the view the server last gave.
    load: (project) => answer(project, api.getEnvironment(project)),
    sync: (project, update) => answer(project, api.syncEnvironment(project, update)),
    deleteLog: (project, name) => answer(project, api.deleteEnvironmentLog(project, name)),

    applyView: (view) =>
      set((state) => {
        const before = state.views[view.project]
        // A new sync starts: the lines of the last one go. Not on the first
        // view of a project, which can come after the first lines of a sync
        // that was already running.
        const starts = before !== undefined && before.state !== 'syncing' && view.state === 'syncing'
        return {
          views: { ...state.views, [view.project]: view },
          lines: starts ? { ...state.lines, [view.project]: [] } : state.lines,
        }
      }),

    forget: (project) =>
      set((state) => {
        const views = { ...state.views }
        const lines = { ...state.lines }
        delete views[project]
        delete lines[project]
        return { views, lines }
      }),

    appendLine: (project, line) =>
      set((state) => {
        const current = state.lines[project] ?? []
        const kept = current.length >= MAX_LINES ? current.slice(current.length - MAX_LINES + 1) : current
        return { lines: { ...state.lines, [project]: [...kept, line] } }
      }),
  }
})

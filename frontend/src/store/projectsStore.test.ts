import { beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { ProjectStatus, ProjectSummary, WsEvent } from '../api/types'
import { byNewestChange, pinnedProjects, useProjectsStore } from './projectsStore'

const idle: ProjectStatus = {
  kind: 'idle', run_kind: null, agent: null, stage: null, stage_index: null, stage_count: null,
  started_at: null, ended_at: null, assistant_working: false,
}
const summary = (id: string, changed_at: string | null = null): ProjectSummary => ({ id, changed_at, status: idle })
const frame = (project: string, status: ProjectStatus, changed_at: string | null): WsEvent => ({
  type: 'project.status',
  seq: 1,
  payload: { project, status, changed_at },
  author: { kind: 'agent_run', id: 'r1' },
})

beforeEach(() => {
  vi.restoreAllMocks()
  useProjectsStore.setState({ projects: [], loaded: false })
})

describe('projectsStore', () => {
  it('takes the list from the server', async () => {
    vi.spyOn(api, 'listProjects').mockResolvedValue({ projects: [summary('a'), summary('b')] })
    await useProjectsStore.getState().load()
    expect(useProjectsStore.getState().projects.map((p) => p.id)).toEqual(['a', 'b'])
    expect(useProjectsStore.getState().loaded).toBe(true)
  })

  it('a project.status frame replaces the status and the last change of its project', () => {
    useProjectsStore.setState({ projects: [summary('a'), summary('b')] })
    const failed = { ...idle, kind: 'failed' as const, stage: '30-x' }
    useProjectsStore.getState().apply(frame('b', failed, '2026-10-01T10:00:00Z'))
    expect(useProjectsStore.getState().projects[1]).toEqual({ id: 'b', changed_at: '2026-10-01T10:00:00Z', status: failed })
    expect(useProjectsStore.getState().projects[0]).toEqual(summary('a'))
  })

  it('a frame for a project it does not know reads the list again', () => {
    const list = vi.spyOn(api, 'listProjects').mockResolvedValue({ projects: [] })
    useProjectsStore.getState().apply(frame('new', idle, null))
    expect(list).toHaveBeenCalled()
  })

  it('ignores every other frame', () => {
    useProjectsStore.setState({ projects: [summary('a')] })
    useProjectsStore.getState().apply({ type: 'canvas.changed', seq: 1, payload: {}, author: { kind: 'user', id: 'local' } })
    expect(useProjectsStore.getState().projects).toEqual([summary('a')])
  })

  it('puts the newest change first, and a project with no change last', () => {
    const list = [summary('old', '2026-09-01T00:00:00Z'), summary('none'), summary('new', '2026-10-01T00:00:00Z')]
    expect([...list].sort(byNewestChange).map((p) => p.id)).toEqual(['new', 'old', 'none'])
  })
})

describe('pinnedProjects', () => {
  const all = [summary('a'), summary('b'), summary('c')]

  it('keeps the order of the pins', () => {
    expect(pinnedProjects(all, ['c', 'a']).map((p) => p.id)).toEqual(['c', 'a'])
  })

  it('leaves out a pin with no project, and answers an empty list when there are no pins', () => {
    expect(pinnedProjects(all, ['gone', 'b']).map((p) => p.id)).toEqual(['b'])
    expect(pinnedProjects(all, undefined)).toEqual([])
  })
})

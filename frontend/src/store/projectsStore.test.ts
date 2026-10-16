import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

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

/** The requests of this test that nobody answered: `afterEach` answers them. */
const unanswered: Array<() => void> = []

/** A list request that the test answers itself. */
function deferred() {
  let resolve!: (projects: ProjectSummary[]) => void
  let reject!: (error: Error) => void
  const promise = new Promise<{ projects: ProjectSummary[] }>((ok, no) => {
    resolve = (projects) => ok({ projects })
    reject = no
  })
  unanswered.push(() => resolve([]))
  return { promise, resolve, reject }
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

// A request that no test answered would hold the module's one slot for the
// tests after it.
afterEach(async () => {
  for (const answer of unanswered.splice(0)) answer()
  await flush()
  await flush()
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

  it('a burst of frames for unknown projects runs one request, and one more after it', async () => {
    const first = deferred()
    const second = deferred()
    const list = vi.spyOn(api, 'listProjects').mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    for (const id of ['x', 'y', 'z']) useProjectsStore.getState().apply(frame(id, idle, null))
    expect(list).toHaveBeenCalledTimes(1)
    first.resolve([summary('x')])
    await flush()
    expect(list).toHaveBeenCalledTimes(2)
    second.resolve([summary('x'), summary('y'), summary('z')])
    await flush()
    expect(list).toHaveBeenCalledTimes(2)
    expect(useProjectsStore.getState().projects.map((p) => p.id)).toEqual(['x', 'y', 'z'])
  })

  it('a load that was in flight does not overwrite a status frame that came after it started', async () => {
    useProjectsStore.setState({ projects: [summary('a'), summary('b')], loaded: true })
    const pending = deferred()
    vi.spyOn(api, 'listProjects').mockReturnValueOnce(pending.promise)
    const loading = useProjectsStore.getState().load()
    const running = { ...idle, kind: 'running' as const, run_kind: 'agent' as const }
    useProjectsStore.getState().apply(frame('a', running, '2026-10-02T10:00:00Z'))
    expect(useProjectsStore.getState().projects[0].status).toEqual(running)
    pending.resolve([summary('a', '2026-10-01T00:00:00Z'), summary('b')])
    await loading
    expect(useProjectsStore.getState().projects[0]).toEqual({ id: 'a', changed_at: '2026-10-02T10:00:00Z', status: running })
    expect(useProjectsStore.getState().projects[1]).toEqual(summary('b'))
  })

  it('a frame of one load does not hold back the list of the next', async () => {
    useProjectsStore.setState({ projects: [summary('a')], loaded: true })
    const first = deferred()
    const second = deferred()
    vi.spyOn(api, 'listProjects').mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const loading = useProjectsStore.getState().load()
    const running = { ...idle, kind: 'running' as const, run_kind: 'agent' as const }
    useProjectsStore.getState().apply(frame('a', running, null))
    first.resolve([summary('a')])
    await loading
    const again = useProjectsStore.getState().load()
    second.resolve([summary('a', '2026-10-03T00:00:00Z')])
    await again
    expect(useProjectsStore.getState().projects[0]).toEqual(summary('a', '2026-10-03T00:00:00Z'))
  })

  it('a load made during a flight ends only after a request that started after the flight, with its result', async () => {
    const first = deferred()
    const second = deferred()
    const list = vi.spyOn(api, 'listProjects').mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const one = useProjectsStore.getState().load()
    // The caller made a project after the first request went out.
    const two = useProjectsStore.getState().load()
    let twoEnded = false
    void two.then(() => (twoEnded = true))
    first.resolve([summary('a')])
    await one
    await flush()
    expect(twoEnded).toBe(false)
    expect(list).toHaveBeenCalledTimes(2)
    expect(useProjectsStore.getState().projects.map((p) => p.id)).toEqual(['a'])
    second.resolve([summary('a'), summary('new')])
    await two
    expect(useProjectsStore.getState().projects.map((p) => p.id)).toEqual(['a', 'new'])
  })

  it('every load made during a flight shares one request after it, and a failed load frees the slot', async () => {
    const first = deferred()
    const list = vi.spyOn(api, 'listProjects').mockReturnValueOnce(first.promise).mockResolvedValue({ projects: [summary('a')] })
    const one = useProjectsStore.getState().load()
    const two = useProjectsStore.getState().load()
    const three = useProjectsStore.getState().load()
    expect(list).toHaveBeenCalledTimes(1)
    first.reject(new Error('down'))
    await expect(one).rejects.toThrow('down')
    await two
    await three
    expect(list).toHaveBeenCalledTimes(2)
    expect(useProjectsStore.getState().projects.map((p) => p.id)).toEqual(['a'])
    await useProjectsStore.getState().load()
    expect(list).toHaveBeenCalledTimes(3)
  })

  it('keeps a frame over the answer only when the frame is not older than the answer', async () => {
    useProjectsStore.setState({ projects: [summary('a'), summary('b')], loaded: true })
    const pending = deferred()
    vi.spyOn(api, 'listProjects').mockReturnValueOnce(pending.promise)
    const loading = useProjectsStore.getState().load()
    const running = { ...idle, kind: 'running' as const, run_kind: 'agent' as const }
    useProjectsStore.getState().apply(frame('a', running, '2026-10-01T10:00:00Z'))
    useProjectsStore.getState().apply(frame('b', running, '2026-10-01T10:00:00Z'))
    // The answer has a newer change for a, and the same one for b.
    pending.resolve([summary('a', '2026-10-01T11:00:00Z'), summary('b', '2026-10-01T10:00:00Z')])
    await loading
    expect(useProjectsStore.getState().projects[0]).toEqual(summary('a', '2026-10-01T11:00:00Z'))
    expect(useProjectsStore.getState().projects[1]).toEqual({ id: 'b', changed_at: '2026-10-01T10:00:00Z', status: running })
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

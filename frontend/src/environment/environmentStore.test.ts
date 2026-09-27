import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'

import type { EnvironmentView } from '../api/types'
import { MAX_LINES, useEnvironmentStore } from './environmentStore'

const view = (overrides: Partial<EnvironmentView> = {}): EnvironmentView => ({
  project: 'demo',
  state: 'ready',
  live: null,
  in_path: 'environment/requirements.in',
  txt_path: 'environment/requirements.txt',
  last_failed_log: null,
  logs: [],
  ...overrides,
})

beforeEach(() => useEnvironmentStore.setState({ views: {}, lines: {} }))
afterEach(() => vi.restoreAllMocks())

describe('environmentStore', () => {
  it('stores the view it is given, by project', () => {
    useEnvironmentStore.getState().applyView(view())
    expect(useEnvironmentStore.getState().views.demo.state).toBe('ready')
  })

  it('clears the lines of a project when a new sync starts', () => {
    const store = useEnvironmentStore.getState()
    store.applyView(view({ state: 'syncing', live: 'sync' }))
    store.appendLine('demo', 'Resolved 5 packages')
    store.appendLine('other', 'kept')
    store.applyView(view({ state: 'ready' }))
    // The lines of the sync that ended stay readable.
    expect(useEnvironmentStore.getState().lines.demo).toEqual(['Resolved 5 packages'])
    store.applyView(view({ state: 'syncing', live: 'update' }))
    expect(useEnvironmentStore.getState().lines.demo).toEqual([])
    expect(useEnvironmentStore.getState().lines.other).toEqual(['kept'])
  })

  it('does not clear the lines when a syncing view comes again', () => {
    const store = useEnvironmentStore.getState()
    store.applyView(view({ state: 'syncing', live: 'sync' }))
    store.appendLine('demo', 'one')
    store.applyView(view({ state: 'syncing', live: 'sync' }))
    expect(useEnvironmentStore.getState().lines.demo).toEqual(['one'])
  })

  it(`keeps at most ${MAX_LINES} lines per project, the newest`, () => {
    const store = useEnvironmentStore.getState()
    for (let i = 0; i < MAX_LINES + 5; i++) store.appendLine('demo', `line ${i}`)
    const lines = useEnvironmentStore.getState().lines.demo
    expect(MAX_LINES).toBe(2000)
    expect(lines).toHaveLength(MAX_LINES)
    expect(lines[0]).toBe('line 5')
    expect(lines[lines.length - 1]).toBe(`line ${MAX_LINES + 4}`)
  })

  it('forget drops the view and the lines of one project only', () => {
    const store = useEnvironmentStore.getState()
    store.applyView(view())
    store.applyView(view({ project: 'other' }))
    store.appendLine('demo', 'old')
    store.forget('demo')
    expect(useEnvironmentStore.getState().views.demo).toBeUndefined()
    expect(useEnvironmentStore.getState().lines.demo).toBeUndefined()
    expect(useEnvironmentStore.getState().views.other).toBeDefined()
  })

  it('applies the answer to a Sync press', async () => {
    useEnvironmentStore.getState().applyView(view())
    vi.spyOn(api, 'syncEnvironment').mockResolvedValue(view({ state: 'syncing', live: 'sync' }))
    await useEnvironmentStore.getState().sync('demo', false)
    expect(useEnvironmentStore.getState().views.demo.state).toBe('syncing')
  })

  it('an answer never overwrites a frame that came while the request was out', async () => {
    useEnvironmentStore.getState().applyView(view({ state: 'stale' }))
    let answer: (value: EnvironmentView) => void = () => {}
    vi.spyOn(api, 'syncEnvironment').mockReturnValue(new Promise((resolve) => (answer = resolve)))
    const pending = useEnvironmentStore.getState().sync('demo', false)
    // The sync starts and ends before its answer lands.
    useEnvironmentStore.getState().applyView(view({ state: 'syncing', live: 'sync' }))
    useEnvironmentStore.getState().applyView(view({ state: 'ready' }))
    answer(view({ state: 'syncing', live: 'sync' }))
    await pending
    expect(useEnvironmentStore.getState().views.demo.state).toBe('ready')
  })
})

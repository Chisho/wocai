import { create } from 'zustand'

import type { RunView, Usage } from '../api/runTypes'
import type { WsEvent } from '../api/types'

export type RunsById = Record<string, RunView>

/**
 * Which runs a query counts. A workflow run (kind `agent` or `stage`, Pass 8)
 * runs the agent's stages with its model; one live workflow run per agent
 * is the rule of the server. A script run (Phase 8C) is a run of the
 * agent's folder, but not of its workflow: it has no stages and no outputs.
 * So the agent card, its stage rows and the edge animation count the
 * workflow runs (the default); the run monitor shows every kind.
 */
export interface RunFilter {
  kind?: RunView['kind'] | 'workflow' | 'any'
}

const WORKFLOW_KINDS: ReadonlySet<RunView['kind']> = new Set(['agent', 'stage'])

/** A run of the agent's stages: an agent run or a stage run. */
export function isWorkflowRun(run: RunView): boolean {
  return WORKFLOW_KINDS.has(run.kind)
}

function matches(run: RunView, filter: RunFilter | undefined): boolean {
  const kind = filter?.kind ?? 'workflow'
  if (kind === 'any') return true
  if (kind === 'workflow') return isWorkflowRun(run)
  return run.kind === kind
}

/**
 * One agent's runs, newest first.
 *
 * `created_at` is UTC ISO-8601 with a `Z` suffix for every run the server
 * emits, and that format sorts correctly as a plain string — comparing the
 * strings avoids Date parsing, which would silently reorder rather than fail
 * if a timestamp ever arrived malformed.
 *
 * Exported as a plain function as well as a store method: a component can
 * select the raw `runs` map (a stable reference) and derive with `useMemo`,
 * instead of calling a method that allocates a fresh array on every store
 * change and re-renders on every unrelated run event.
 */
export function runsForAgent(runs: RunsById, agentPath: string, filter?: RunFilter): RunView[] {
  return Object.values(runs)
    .filter((run) => run.agent_path === agentPath && matches(run, filter))
    .sort((a, b) => (a.created_at < b.created_at ? 1 : -1))
}

/** Pending and running are the two live statuses; every other one has ended. */
const LIVE: ReadonlySet<RunView['status']> = new Set(['pending', 'running'])

/** The four statuses a run never leaves once reached. */
const TERMINAL: ReadonlySet<RunView['status']> = new Set([
  'finished',
  'failed',
  'cancelled',
  'interrupted',
])

export function activeRun(runs: RunsById, agentPath: string, filter?: RunFilter): RunView | undefined {
  return runsForAgent(runs, agentPath, filter).find((run) => LIVE.has(run.status))
}

/**
 * Every agent with a live run, as one sorted, newline-joined string of agent
 * paths ("" when none). A string on purpose: the canvas selects it to animate
 * the edges into a running agent (D13), and a primitive compares equal across
 * the many `run.changed` frames that leave the set unchanged, so those frames
 * re-render nothing there.
 */
export function liveAgentKey(runs: RunsById, filter?: RunFilter): string {
  const paths = new Set<string>()
  for (const run of Object.values(runs)) if (LIVE.has(run.status) && matches(run, filter)) paths.add(run.agent_path)
  return [...paths].sort().join('\n')
}

export function latestRun(runs: RunsById, agentPath: string, filter?: RunFilter): RunView | undefined {
  return runsForAgent(runs, agentPath, filter)[0]
}

/**
 * What to print for a run's or a stage's token spend.
 *
 * A provider that reports no usage sets `usage_known: false`. Printing `0`
 * there would be a spend counter that lies — the same defect class as a canvas
 * that lies — so this says "unknown" instead. SPEC §8 meters spend; it does
 * not license inventing it. `budget` is optional: a stage total has no single
 * budget of its own to show against, only the run's `RunView.budget` does.
 */
export function spendLabel(usage: Usage, usageKnown: boolean, budget?: number | null): string {
  if (!usageKnown) return 'unknown'
  const spent = (usage.prompt_tokens + usage.completion_tokens).toLocaleString()
  return budget ? `${spent} / ${budget.toLocaleString()} tok` : `${spent} tok`
}

/**
 * What share of the prompt tokens the provider's cache served, as one
 * percent rounded down ("82% cached") — or `null`, and nothing is shown.
 *
 * Shown only when the usage is known AND some call reported a cache field
 * (`cache_reported`). A provider that never reports the cache is not a 0%
 * hit rate; it is an unknown one, and "0%" would lie the same way a spend
 * of 0 would. A call with no cache field still counts its prompt tokens, so
 * the percent is a lower bound; rounded down, it claims no more than that.
 */
export function hitRateLabel(usage: Usage, usageKnown: boolean, cacheReported: boolean): string | null {
  if (!usageKnown || !cacheReported || usage.prompt_tokens <= 0) return null
  return `${Math.floor((usage.cached_tokens * 100) / usage.prompt_tokens)}% cached`
}

/** "20-classify · 1/2" — where a run stands, in one line. A stage run runs
 *  one stage of the workflow, so "0/1" would read as the whole workflow:
 *  it says "20-classify · stage run" instead. */
export function stageSummary(run: RunView): string {
  if (run.stage_run) return `${run.stage_run.stage} · stage run`
  const done = run.stages.filter((s) => s.status === 'finished' || s.status === 'skipped').length
  const current =
    run.stages.find((s) => s.status === 'running') ??
    run.stages.find((s) => s.status === 'failed' || s.status === 'interrupted')
  return `${current ? current.folder : run.status} · ${done}/${run.stages.length}`
}

interface RunStoreState {
  runs: RunsById
  seq: number
  resetRuns: () => void
  replaceRuns: (runs: RunView[], seq?: number) => void
  resyncRuns: (runs: RunView[]) => void
  upsertRun: (run: RunView) => void
  applyRunEvent: (event: WsEvent) => void
  runsForAgent: (agentPath: string, filter?: RunFilter) => RunView[]
  activeRun: (agentPath: string, filter?: RunFilter) => RunView | undefined
}

export const useRunStore = create<RunStoreState>((set, get) => ({
  runs: {},
  seq: 0,

  resetRuns: () => set({ runs: {}, seq: 0 }),

  // Same discipline as canvasStore.replaceFromServer: the server is
  // authoritative, so replace, never merge. A run the server stopped
  // reporting (deleted with the run route) disappears here too, instead of
  // lingering in the monitor as a run nothing can act on.
  //
  // One exception, the BUG-023 rule of `upsertRun`: a GET that the server
  // answered before a run's final `run.changed` frame can reach us after the
  // frame. It carries a live snapshot, and it never revives a run that the
  // store already holds as terminal. The next frame of a real resume still
  // does.
  replaceRuns: (runs, seq) =>
    set((state) => ({
      runs: Object.fromEntries(
        runs.map((run) => {
          const stored = state.runs[run.run_id]
          const keep = stored && TERMINAL.has(stored.status) && LIVE.has(run.status)
          return [run.run_id, keep ? stored : run]
        }),
      ),
      seq: seq ?? state.seq,
    })),

  // A full resync over a freshly opened socket, clearing the high-water mark
  // for the same reason canvasStore.resync does: after a backend restart the
  // hub's sequence begins at 1 again, and keeping the old mark would discard
  // every event from the new backend while the header still reads "open".
  resyncRuns: (runs) => get().replaceRuns(runs, 0),

  // For a RunView that arrives as an HTTP response (start, resume, cancel) —
  // still server truth, just not over the socket. It carries no `seq`, so it
  // cannot participate in the ordering; the run.changed frames that follow
  // overwrite it, and a run always ends with one. Writing it immediately is
  // what makes the Run button feel like it did something while the socket is
  // mid-reconnect.
  //
  // BUG-023: under a fast enough loop the run's final run.changed frame can
  // arrive over the socket before this HTTP response does, so the response
  // — carrying an earlier, live snapshot — would overwrite the terminal one
  // the frame already wrote. Since neither side carries a `seq` that orders
  // against the other, the fix is by status instead: once the stored run has
  // reached a terminal status, an incoming live one never displaces it (the
  // next run.changed frame, e.g. from a resume, still will — this only
  // guards the HTTP response itself). A stored live run is still replaced,
  // terminal-over-terminal is still replaced, and a run id never seen before
  // is always written. One consequence: a resume's HTTP response (live over
  // a stored terminal run) is dropped too — the `run.changed` frame the
  // backend's `_persist` sends right after carries the same snapshot.
  upsertRun: (run) =>
    set((state) => {
      const stored = state.runs[run.run_id]
      if (stored && TERMINAL.has(stored.status) && LIVE.has(run.status)) return state
      return { runs: { ...state.runs, [run.run_id]: run } }
    }),

  applyRunEvent: (event) => {
    if (event.type !== 'run.changed') return
    if (event.seq <= get().seq) return // stale or duplicate frame
    const run = event.payload as RunView
    set((state) => ({ seq: event.seq, runs: { ...state.runs, [run.run_id]: run } }))
  },

  runsForAgent: (agentPath, filter) => runsForAgent(get().runs, agentPath, filter),
  activeRun: (agentPath, filter) => activeRun(get().runs, agentPath, filter),
}))

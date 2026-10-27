import { useLayoutEffect, useMemo, useRef, useState } from 'react'

import type { RunView } from '../api/runTypes'
import { SegmentedControl } from '../design/SegmentedControl'
import { isLiveRun } from '../runs/runActions'
import { runTone, runWord, stageRunBadge } from '../runs/runStatus'
import { useRunStore } from '../store/runStore'
import { formatClock, formatWhen } from '../time'
import { splitPath } from '../windows/paths'
import { useOpenWindow } from '../windows/useOpenWindow'
import { isStreamNote, parseRunLog, type ConsoleKind, type ConsoleLine } from './parseRunLog'
import { useRunLogTail } from './useRunLogTail'

/** The Console shows the last 2,000 lines; "Open run.log" shows them all. */
export const CONSOLE_LINE_LIMIT = 2_000
const FOLLOW_SLACK_PX = 8

const ROW_CLASS: Record<ConsoleKind, string> = {
  stage: 'stage',
  event: '',
  message: '',
  tool: 'tool',
  output: 'out',
  raw: 'note',
  stdout: 'out',
  stderr: 'err',
  error: 'err',
  end: 'ok',
}

const PREFIX: Partial<Record<ConsoleKind, string>> = { tool: '› ', end: '✓ ' }

interface Shown {
  runId: string
  folder: string
  label: string
  /** True when the user chose the run: a new run does not take its place. */
  chosen: boolean
}

const newestFirst = (a: RunView, b: RunView) => (a.created_at < b.created_at ? 1 : -1)

const showRun = (run: RunView, chosen: boolean, now: Date): Shown => ({
  runId: run.run_id,
  folder: `${run.agent_path}/runs/${run.run_id}`,
  label: runLabel(run, now),
  chosen,
})

function runLabel(run: RunView, now: Date): string {
  const kind = run.kind === 'script' ? ' · script' : run.stage_run ? ` · ${stageRunBadge(run.stage_run)}` : ''
  return `${run.agent}${kind} · ${formatWhen(run.created_at, now)} · ${runWord(run.status)}`
}

/** A script run that ended by itself or was stopped by a rail wrote the
 *  whole streams (`runs.py`); one that was cancelled, or that Wocai
 *  could not run, wrote none. */
const STREAMS_WRITTEN: ReadonlySet<string> = new Set(['exit', 'timeout', 'killed'])

const isErrorLine = (line: ConsoleLine) =>
  line.kind === 'stage' || line.kind === 'error' || (line.kind === 'stderr' && !isStreamNote(line))

/**
 * The live log of a run (SPEC §4, Console.md): stage headings, what Copilot
 * said, its tool calls and what they gave back, script output, errors. It
 * reads `run.log` of the run and adds no state.
 */
export function Console({ projectId }: { projectId: string }) {
  const runs = useRunStore((s) => s.runs)
  const openWindow = useOpenWindow()
  const ordered = useMemo(() => Object.values(runs).sort(newestFirst), [runs])
  const auto = ordered.find(isLiveRun) ?? ordered[0]
  // eslint-disable-next-line react/purity -- read once per render, not stored
  const now = new Date()
  const [shown, setShown] = useState<Shown | null>(null)

  // Which run to show: the running run, else the newest. A run that starts
  // later takes the place of the shown one, unless the user chose a run. A
  // shown run that is deleted stays, with a note, until a run is live: that
  // run takes its place. Adjusted during render, React's pattern for state
  // that follows a store value.
  if (
    auto &&
    (shown === null ||
      (!shown.chosen && shown.runId !== auto.run_id && (runs[shown.runId] !== undefined || isLiveRun(auto))))
  ) {
    setShown(showRun(auto, false, now))
  }

  const run = shown ? runs[shown.runId] : undefined
  const deleted = shown !== null && run === undefined
  const { text, gone, cut } = useRunLogTail(projectId, shown ? `${shown.folder}/run.log` : null)
  const lines = useMemo(() => parseRunLog(text), [text])
  const [errorsOnly, setErrorsOnly] = useState(false)
  const filtered = useMemo(() => (errorsOnly ? lines.filter(isErrorLine) : lines), [lines, errorsOnly])
  const visible = filtered.length > CONSOLE_LINE_LIMIT ? filtered.slice(-CONSOLE_LINE_LIMIT) : filtered
  const live = run !== undefined && isLiveRun(run)
  // A run that has not written its log yet answers 404 as well: the note is
  // for a log that was there (lines shown) or a run that is deleted.
  const logGone = gone && lines.length > 0

  // Follow (Console.md): keep the view at the end while the user is there.
  const [follow, setFollow] = useState(true)
  const scrollRef = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const element = scrollRef.current
    if (follow && element) element.scrollTop = element.scrollHeight
  }, [visible, follow])
  const onScroll = () => {
    const element = scrollRef.current
    if (!element) return
    const atEnd = element.scrollHeight - element.scrollTop - element.clientHeight < FOLLOW_SLACK_PX
    if (atEnd !== follow) setFollow(atEnd)
  }

  if (shown === null) {
    return (
      <section className="wc-console-panel" aria-label="Console" data-testid="console">
        <p className="wc-files-empty">No runs yet. The log of a run shows here when it starts.</p>
      </section>
    )
  }

  const choose = (runId: string) => {
    const next = runs[runId]
    if (next) setShown(showRun(next, true, now))
  }

  const script = run?.script ?? null

  return (
    <section className="wc-console-panel" aria-label="Console" data-testid="console">
      <div className="wc-console-bar">
        <span className={`wc-dot ${run ? runTone(run.status) : 'idle'}`} aria-hidden="true" />
        <select className="wc-field wc-select" aria-label="Run" value={shown.runId} onChange={(event) => choose(event.target.value)}>
          {deleted && <option value={shown.runId}>{`${shown.label} (deleted)`}</option>}
          {ordered.map((candidate) => (
            <option key={candidate.run_id} value={candidate.run_id}>
              {runLabel(candidate, now)}
            </option>
          ))}
        </select>
        <SegmentedControl
          label="Show"
          value={errorsOnly ? 'errors' : 'all'}
          options={[
            { value: 'all', label: 'All' },
            { value: 'errors', label: 'Errors' },
          ]}
          onChange={(value) => setErrorsOnly(value === 'errors')}
        />
        <span className="wc-spacer" />
        <button type="button" className="wc-btn" aria-pressed={follow} title="Keep the view at the end of the log" onClick={() => setFollow(true)}>
          Follow
        </button>
        {script && script.ended !== null && STREAMS_WRITTEN.has(script.ended) && !deleted && (
          <>
            <button type="button" className="wc-btn" onClick={() => openWindow(`${shown.folder}/stdout.txt`)}>
              Open stdout.txt
            </button>
            <button type="button" className="wc-btn" onClick={() => openWindow(`${shown.folder}/stderr.txt`)}>
              Open stderr.txt
            </button>
          </>
        )}
        <button type="button" className="wc-btn" disabled={deleted || gone} onClick={() => openWindow(`${shown.folder}/run.log`)}>
          Open run.log
        </button>
      </div>
      {(deleted || logGone) && (
        <p className="wc-console-note" role="status">
          {deleted
            ? 'This run was deleted. The lines below are what the Console showed.'
            : 'run.log is gone. The lines below are what the Console showed.'}
        </p>
      )}
      <div className="wc-console" ref={scrollRef} onScroll={onScroll} role="log" aria-label="Run log">
        {(filtered.length > CONSOLE_LINE_LIMIT || cut) && (
          <div className="wc-line note">
            <span className="t" />
            <span className="m">Earlier lines are in run.log.</span>
          </div>
        )}
        {visible.map((line, index) => {
          const note = isStreamNote(line)
          const tail = live && index === visible.length - 1 ? ' live' : ''
          return (
            <div key={index} className={`wc-line ${note ? 'out note' : ROW_CLASS[line.kind]}${tail}`}>
              <span className="t">{line.time ? formatClock(line.time) : ''}</span>
              <span className="m">
                {PREFIX[line.kind] ?? ''}
                {line.text}
              </span>
            </div>
          )
        })}
        {script && script.ended === null && (
          <div className="wc-line out live">
            <span className="t" />
            <span className="m">
              Running <code>{splitPath(script.path).name}</code>…
            </span>
          </div>
        )}
      </div>
    </section>
  )
}

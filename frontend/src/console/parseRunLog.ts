/**
 * `run.log` as Console lines (SPEC §4, Console.md). The format (`runtime/report.py`):
 * each event is one line, `<ISO time> [<kind>] <detail>`, and the detail of a stage event starts
 * with the stage folder (`10-extract …`). The events of Copilot in a stage
 * (`copilot/events.py`) have the kinds `message` (what Copilot said),
 * `tool` (a tool call: `<stage> <tool> <arguments>`), `output` (what a tool
 * gave back: `<stage> <tool>: <text>`), `raw` (a line that Wocai cannot
 * read) and `error`. A line of exactly four spaces and `stdout | ` or
 * `stderr | ` continues the event above it: the streams of a script run.
 */
export type ConsoleKind =
  | 'stage'
  | 'event'
  | 'message'
  | 'tool'
  | 'output'
  | 'raw'
  | 'stdout'
  | 'stderr'
  | 'error'
  | 'end'

export interface ConsoleLine {
  kind: ConsoleKind
  /** The ISO time of the event; null for a heading and a stream line. */
  time: string | null
  /** The stage folder the line belongs to; null outside a stage. */
  stage: string | null
  text: string
}

// The line breaks of Python's `str.splitlines`, which the backend uses for
// the stream lines.
// eslint-disable-next-line no-control-regex -- control characters are the point
const LINE_BREAK = /\r\n|[\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029]/
const EVENT = /^(\S+) \[([a-z_]+)\] ?(.*)$/
const STREAM = /^ {4}(stdout|stderr) \|(?: (.*))?$/
const STAGE = /^(\d+-\S+)(?: (.*))?$/
const NOTE = /^… \(.*\)$/
const RUN_KINDS: ReadonlySet<string> = new Set(['script', 'copy', 'warn'])

export function parseRunLog(text: string): ConsoleLine[] {
  const lines: ConsoleLine[] = []
  let stage: string | null = null
  for (const raw of text.split(LINE_BREAK)) {
    if (raw.trim() === '') continue
    const stream = STREAM.exec(raw)
    if (stream) {
      lines.push({ kind: stream[1] as 'stdout' | 'stderr', time: null, stage, text: stream[2] ?? '' })
      continue
    }
    const event = EVENT.exec(raw)
    if (!event) {
      lines.push({ kind: 'event', time: null, stage, text: raw })
      continue
    }
    const [, time, kind, detail] = event
    // A line of the run, not of a stage: a script run's command, the copy of
    // a stage run and a warning (Pass 8). Its text is never read as a stage
    // folder, and the stage line after it gets its heading again.
    if (RUN_KINDS.has(kind)) {
      stage = null
      lines.push({ kind: classify(kind, detail), time, stage, text: detail })
      continue
    }
    const located = STAGE.exec(detail)
    let body = detail
    if (located) {
      if (located[1] !== stage) {
        stage = located[1]
        lines.push({ kind: 'stage', time: null, stage, text: stage })
      }
      body = located[2] ?? ''
    }
    lines.push({ kind: classify(kind, body), time, stage, text: body })
  }
  return lines
}

// The `[end]` body of a run that went well is "finished" (`runs.py` adds
// ": <reason>" to every other end). Every other `[end]` is a stop that the
// user must see: a failed run, a cancel.
const FINISHED_END = /^finished$/

// The `[stage]` line at the end of a stage attempt names how it ended
// (`runs.py`): "attempt 2 ended: finish_stage" went well; "ended:
// no_result: …", "ended: copilot_error: …", "ended: time_limit: …" and the
// others are stops.
const STAGE_END = /^attempt \d+ ended: (\w+)/

/** The kinds of Copilot's events, each with its own style. */
const COPILOT_KINDS: ReadonlySet<string> = new Set(['message', 'tool', 'output', 'raw'])

function classify(kind: string, body: string): ConsoleKind {
  if (COPILOT_KINDS.has(kind)) return kind as ConsoleKind
  if (kind === 'error' || kind === 'stop') return 'error'
  if (kind === 'end') return FINISHED_END.test(body) ? 'end' : 'error'
  if (kind === 'stage') {
    const ended = STAGE_END.exec(body)
    if (ended) return ended[1] === 'finish_stage' ? 'end' : 'error'
  }
  return 'event'
}

/** The first line of a cut stream says what is not shown: the Console shows
 *  it muted, as part of its stream, and never as an error. */
export function isStreamNote(line: ConsoleLine): boolean {
  return (line.kind === 'stdout' || line.kind === 'stderr') && NOTE.test(line.text)
}

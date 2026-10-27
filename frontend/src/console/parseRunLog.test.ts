import { describe, expect, it } from 'vitest'

import { isStreamNote, parseRunLog } from './parseRunLog'

const T = '2026-10-01T10:00:00Z'

describe('parseRunLog', () => {
  it('puts a stage heading where the stage folder changes, and takes the folder out of the text', () => {
    const lines = parseRunLog(
      [
        `${T} [stage] 10-extract attempt 1 started; Copilot model the default of Copilot; time limit 20 min`,
        `${T} [message] 10-extract I read the input first.`,
        `${T} [stage] 20-check attempt 1 started; Copilot model gpt-5; time limit 20 min`,
      ].join('\n'),
    )
    expect(lines.map((l) => [l.kind, l.text])).toEqual([
      ['stage', '10-extract'],
      ['event', 'attempt 1 started; Copilot model the default of Copilot; time limit 20 min'],
      ['message', 'I read the input first.'],
      ['stage', '20-check'],
      ['event', 'attempt 1 started; Copilot model gpt-5; time limit 20 min'],
    ])
    expect(lines[1]).toMatchObject({ time: T, stage: '10-extract' })
  })

  it('reads the events of Copilot: a message, a tool call, its output, a raw line and an error', () => {
    const lines = parseRunLog(
      [
        `${T} [message] 10-x I will count the rows.`,
        `${T} [tool] 10-x powershell {"command": "python count.py"}`,
        `${T} [output] 10-x powershell: rows: 3`,
        `${T} [raw] 10-x not json`,
        `${T} [error] 10-x Copilot CLI is not logged in.`,
      ].join('\n'),
    )
    expect(lines.slice(1).map((l) => [l.kind, l.text])).toEqual([
      ['message', 'I will count the rows.'],
      ['tool', 'powershell {"command": "python count.py"}'],
      ['output', 'powershell: rows: 3'],
      ['raw', 'not json'],
      ['error', 'Copilot CLI is not logged in.'],
    ])
  })

  it('reads the end of a stage attempt: finish-stage is ok, every other end is an error', () => {
    const body: Record<string, string> = {
      'attempt 1 ended: finish_stage': 'end',
      'attempt 1 ended: no_result: Copilot ended without `wocai finish-stage`.': 'error',
      'attempt 2 ended: copilot_error: not logged in': 'error',
      'attempt 1 ended: time_limit: The stage passed its time limit of 20 min.': 'error',
      'attempt 1 ended: fail_stage: the input is empty': 'error',
    }
    for (const [text, kind] of Object.entries(body)) {
      expect(parseRunLog(`${T} [stage] 10-x ${text}`).at(-1)).toMatchObject({ kind, stage: '10-x', text })
    }
  })

  it('reads the continuation lines of a script run as lines of the run above them', () => {
    const lines = parseRunLog(
      [
        `${T} [script] agents/a/workspace/tool.py`,
        '    stdout | rows: 3',
        '    stderr | Traceback (most recent call last):',
        '    stderr | ValueError: bad',
      ].join('\n'),
    )
    expect(lines.slice(1).map((l) => [l.kind, l.time, l.stage, l.text])).toEqual([
      ['stdout', null, null, 'rows: 3'],
      ['stderr', null, null, 'Traceback (most recent call last):'],
      ['stderr', null, null, 'ValueError: bad'],
    ])
  })

  it('takes a continuation line only with exactly four spaces', () => {
    const [three, five] = parseRunLog('   stdout | a\n     stdout | b')
    expect(three).toMatchObject({ kind: 'event', text: '   stdout | a' })
    expect(five).toMatchObject({ kind: 'event', text: '     stdout | b' })
  })

  it('splits lines as Python splitlines does', () => {
    const lines = parseRunLog('    stdout | a\r\n    stdout | b\r    stdout | c     stdout | d')
    expect(lines.map((l) => l.text)).toEqual(['a', 'b', 'c', 'd'])
  })

  it('reads the first line of a cut stream as a note of that stream, not as an error', () => {
    const lines = parseRunLog(
      [
        '    stderr | … (1200 characters before this are not shown)',
        '    stdout | … (the output cap did not keep all of this stream; the last line tells more)',
        '    stderr | … not a note',
      ].join('\n'),
    )
    expect(lines.map((l) => [l.kind, isStreamNote(l)])).toEqual([
      ['stderr', true],
      ['stdout', true],
      ['stderr', false],
    ])
  })

  it('reads a script run: the [script] line, its streams, then [end]', () => {
    const lines = parseRunLog(
      [
        `${T} [script] agents/a/workspace/tool.py --fast`,
        '    stdout | done',
        '    stderr | warning: slow',
        `${T} [end] finished`,
      ].join('\n'),
    )
    expect(lines.map((l) => [l.kind, l.stage, l.text])).toEqual([
      ['event', null, 'agents/a/workspace/tool.py --fast'],
      ['stdout', null, 'done'],
      ['stderr', null, 'warning: slow'],
      ['end', null, 'finished'],
    ])
  })

  it('reads the end of a run: finished is ok; failed, cancelled and the rest are errors', () => {
    const body: Record<string, string> = {
      finished: 'end',
      'failed: exit code 3': 'error',
      'failed: timed out after 30 s': 'error',
      cancelled: 'error',
      'cancelled: Cancelled by the user': 'error',
      interrupted: 'error',
    }
    for (const [text, kind] of Object.entries(body)) {
      expect(parseRunLog(`${T} [end] ${text}`)).toEqual([{ kind, time: T, stage: null, text }])
    }
  })

  it('reads a [stop] line (the backend stopped) as an error', () => {
    const lines = parseRunLog(`${T} [stop] backend stopped during 10-x; run interrupted`)
    expect(lines).toEqual([{ kind: 'error', time: T, stage: null, text: 'backend stopped during 10-x; run interrupted' }])
  })

  it('keeps copy and warn lines as events under no stage', () => {
    const lines = parseRunLog(
      [
        `${T} [warn] Stage 10-extract declared no result in run r1, so nothing of it was copied.`,
        `${T} [copy] 3 files, 12 MB from run r1 (10-extract, 20-classify)`,
        `${T} [stage] 30-report attempt 1 started; Copilot model gpt-5; time limit 20 min`,
        `${T} [stage] 30-report attempt 1 ended: finish_stage`,
        // A resume writes the upstream warnings again, after the stage lines.
        `${T} [warn] 20-classify: Upstream Output report.md of agent b is stale: Stale.`,
        `${T} [copy] no file to copy from run r1 (10-extract)`,
        `${T} [stage] 30-report attempt 2 started; Copilot model gpt-5; time limit 20 min`,
      ].join('\n'),
    )
    expect(lines.map((l) => [l.kind, l.stage, l.text])).toEqual([
      ['event', null, 'Stage 10-extract declared no result in run r1, so nothing of it was copied.'],
      ['event', null, '3 files, 12 MB from run r1 (10-extract, 20-classify)'],
      ['stage', '30-report', '30-report'],
      ['event', '30-report', 'attempt 1 started; Copilot model gpt-5; time limit 20 min'],
      ['end', '30-report', 'attempt 1 ended: finish_stage'],
      ['event', null, '20-classify: Upstream Output report.md of agent b is stale: Stale.'],
      ['event', null, 'no file to copy from run r1 (10-extract)'],
      ['stage', '30-report', '30-report'],
      ['event', '30-report', 'attempt 2 started; Copilot model gpt-5; time limit 20 min'],
    ])
  })

  it('skips empty lines and keeps a line out of the format as an event', () => {
    expect(parseRunLog('\n\nsomething else\n')).toEqual([{ kind: 'event', time: null, stage: null, text: 'something else' }])
  })
})

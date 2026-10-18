import { describe, expect, it } from 'vitest'

import { isStreamNote, parseRunLog } from './parseRunLog'

const T = '2026-10-01T10:00:00Z'

describe('parseRunLog', () => {
  it('puts a stage heading where the stage folder changes, and takes the folder out of the text', () => {
    const lines = parseRunLog(
      [
        `${T} [iteration] 10-extract #1 calling m`,
        `${T} [iteration] 10-extract #1 m replied [100p/5c]`,
        `${T} [iteration] 20-check #1 calling m`,
      ].join('\n'),
    )
    expect(lines.map((l) => [l.kind, l.text])).toEqual([
      ['stage', '10-extract'],
      ['event', 'calling m'],
      ['event', 'm replied [100p/5c]'],
      ['stage', '20-check'],
      ['event', 'calling m'],
    ])
    expect(lines[1]).toMatchObject({ time: T, stage: '10-extract' })
  })

  it('reads a tool call, an ok result and an error result', () => {
    const lines = parseRunLog(
      [
        `${T} [tool_call] 10-x #2 read_file {"path": "files/a.csv"}`,
        `${T} [tool_result] 10-x #2 read_file: ok — a,b`,
        `${T} [tool_result] 10-x #3 run_script: error — Traceback`,
      ].join('\n'),
    )
    expect(lines.slice(1).map((l) => [l.kind, l.text])).toEqual([
      ['tool', 'read_file {"path": "files/a.csv"}'],
      ['event', 'read_file: ok — a,b'],
      ['error', 'run_script: error — Traceback'],
    ])
  })

  it('reads the continuation lines of a script call as lines of the stage above them', () => {
    const lines = parseRunLog(
      [
        `${T} [tool_result] 10-x #3 run_script: error — exit 1`,
        '    stdout | rows: 3',
        '    stderr | Traceback (most recent call last):',
        '    stderr | ValueError: bad',
      ].join('\n'),
    )
    expect(lines.slice(2).map((l) => [l.kind, l.time, l.stage, l.text])).toEqual([
      ['stdout', null, '10-x', 'rows: 3'],
      ['stderr', null, '10-x', 'Traceback (most recent call last):'],
      ['stderr', null, '10-x', 'ValueError: bad'],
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
        '    stdout | … (the script worker did not keep all of this stream; the last line tells more)',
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

  it('reads every end form of the backend: only a finished end is ok', () => {
    const body: Record<string, string> = {
      'stage finished': 'end',
      'turn finished': 'end',
      'stage failed': 'error',
      'Stopped after 12 iterations, the limit for this stage. The stage was not finished.': 'error',
      'Stopped after spending 5200 tokens, reaching the 5000-token budget for this stage.': 'error',
    }
    for (const [text, kind] of Object.entries(body)) {
      const lines = parseRunLog(`${T} [end] 10-x #4 ${text}`)
      expect(lines.at(-1)).toMatchObject({ kind, text })
    }
  })

  it('reads the end of a script run: finished is ok; failed, cancelled and the rest are errors', () => {
    const body: Record<string, string> = {
      finished: 'end',
      'failed: exit code 3': 'error',
      'failed: timed out after 30 s': 'error',
      'failed: script worker unavailable (/s): refused': 'error',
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

  it('keeps summary lines as continuation lines, never as events', () => {
    const lines = parseRunLog(
      [
        `${T} [compact] 10-x #1 42 messages → summary of about 1,800 tokens`,
        '    summary | ## Task state',
        `    summary | ${T} [end] 10-x #1 stage failed`,
        `    summary | ${T} [stop] backend stopped`,
        '    summary | 20-other #2 looks like a stage',
        '    summary |',
        '    summary | … (12 characters not shown)',
        `${T} [end] 10-x #1 stage finished`,
      ].join('\n'),
    )
    expect(lines.map((l) => [l.kind, l.time, l.stage, l.text])).toEqual([
      ['stage', null, '10-x', '10-x'],
      ['event', T, '10-x', '42 messages → summary of about 1,800 tokens'],
      ['summary', null, '10-x', '## Task state'],
      ['summary', null, '10-x', `${T} [end] 10-x #1 stage failed`],
      ['summary', null, '10-x', `${T} [stop] backend stopped`],
      ['summary', null, '10-x', '20-other #2 looks like a stage'],
      ['summary', null, '10-x', ''],
      ['summary', null, '10-x', '… (12 characters not shown)'],
      ['end', T, '10-x', 'stage finished'],
    ])
    expect(lines.some((l) => isStreamNote(l))).toBe(false)
  })

  it('skips empty lines and keeps a line out of the format as an event', () => {
    expect(parseRunLog('\n\nsomething else\n')).toEqual([{ kind: 'event', time: null, stage: null, text: 'something else' }])
  })
})

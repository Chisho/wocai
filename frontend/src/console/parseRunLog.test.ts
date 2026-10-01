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

  it('reads a failed end, a [fail] line and an end that went well', () => {
    const lines = parseRunLog(
      [
        `${T} [end] 10-x #4 stage failed`,
        `${T} [fail] 10-x budget used up`,
        `${T} [end] failed: worker unavailable`,
        `${T} [end] 20-y #2 stage finished`,
      ].join('\n'),
    )
    expect(lines.filter((l) => l.kind !== 'stage').map((l) => l.kind)).toEqual(['error', 'error', 'error', 'end'])
  })

  it('skips empty lines and keeps a line out of the format as an event', () => {
    expect(parseRunLog('\n\nsomething else\n')).toEqual([{ kind: 'event', time: null, stage: null, text: 'something else' }])
  })
})

import { useCallback, useEffect, useRef, useState } from 'react'

import { ApiError, api, RANGE_MAX_BYTES } from '../api/client'
import { fileChangeSeq, useCanvasStore } from '../store/canvasStore'
import { splitPath } from '../windows/paths'

/** A burst of writes makes one read (R8). */
export const TAIL_DEBOUNCE_MS = 250
const MAX_ROUNDS = 64
/** The kept text holds at most this many lines: four times the 2,000 lines
 *  the Console shows (`CONSOLE_LINE_LIMIT`). The margin is for the Errors
 *  filter, which looks further back for its lines. A run of any length
 *  parses a text of this size every 250 ms, not all of its log. */
export const TAIL_MAX_LINES = 8_000
const encoder = new TextEncoder()

interface Shown {
  path: string | null
  text: string
  gone: boolean
  /** Lines before the kept text were dropped. */
  cut: boolean
}

/** The last `max` lines of `text` (whole lines, each ends with a line
 *  break), and whether it dropped any. */
function keepLastLines(text: string, max: number): { text: string; cut: boolean } {
  let start = text.length
  for (let lines = 0; lines < max && start > 0; lines += 1) {
    start = start < 2 ? 0 : text.lastIndexOf('\n', start - 2) + 1
  }
  return start > 0 ? { text: text.slice(start), cut: true } : { text, cut: false }
}

interface Job {
  /** Moves on each new path: an answer for an older path is dropped. */
  generation: number
  /** The byte where the next read starts; null before the first read. */
  offset: number | null
  timer: ReturnType<typeof setTimeout> | null
  reading: boolean
  again: boolean
}

/**
 * Reads what the file got since the last read: whole lines only, and the
 * byte where the next read starts. The server says where its text ends
 * (`FileRange.end`, a byte offset); a part of a line after the last line
 * break is read again next time. With no offset yet it reads the last
 * 256 KiB and drops the first line, which can be cut. A file that is now
 * shorter than the offset was written again: it is read again from its end.
 */
async function readNew(projectId: string, path: string, from: number | null) {
  let offset = from
  let replace = from === null
  let text = ''
  for (let round = 0; round < MAX_ROUNDS; round += 1) {
    const range = await api.readRange(projectId, path, offset ?? -RANGE_MAX_BYTES)
    if (offset !== null && range.size < offset) {
      offset = null
      replace = true
      text = ''
      continue
    }
    let chunk = range.text
    if (offset === null && range.offset > 0) chunk = chunk.slice(chunk.indexOf('\n') + 1)
    const end = range.end
    const cut = chunk.lastIndexOf('\n') + 1
    text += chunk.slice(0, cut)
    offset = end - encoder.encode(chunk.slice(cut)).length
    if (end >= range.size) break
  }
  return { text, offset: offset ?? 0, replace }
}

/**
 * The text of a growing log file (R8). The first read takes the last
 * 256 KiB. After that, each `file.changed` frame for the file, or for its
 * folder (a deleted run), starts a read from the last offset 250 ms later;
 * the changes in those 250 ms go into the same read. A 404 `not_found` sets
 * `gone` and keeps the text that was shown. A project that is not there
 * (`project_not_found`) is a failure like any other: the log is not gone.
 * No new file, event or server state.
 */
export function useRunLogTail(projectId: string, path: string | null): { text: string; gone: boolean; cut: boolean } {
  const fileSeq = useCanvasStore(fileChangeSeq(path))
  const folderSeq = useCanvasStore(fileChangeSeq(path === null ? null : splitPath(path).folder))
  const [shown, setShown] = useState<Shown>({ path: null, text: '', gone: false, cut: false })
  const job = useRef<Job>({ generation: 0, offset: null, timer: null, reading: false, again: false })

  const schedule = useCallback(
    function again(delay: number) {
      const current = job.current
      if (path === null) return
      if (current.reading) {
        current.again = true
        return
      }
      if (current.timer !== null) return
      const generation = current.generation
      current.timer = setTimeout(() => {
        current.timer = null
        current.reading = true
        readNew(projectId, path, current.offset)
          .then(
            (result) => {
              if (generation !== current.generation) return
              current.offset = result.offset
              setShown((before) => {
                const fresh = result.replace || before.path !== path
                const kept = keepLastLines(fresh ? result.text : before.text + result.text, TAIL_MAX_LINES)
                return { path, gone: false, text: kept.text, cut: kept.cut || (!fresh && before.cut) }
              })
            },
            (failure: unknown) => {
              if (generation !== current.generation) return
              if (failure instanceof ApiError && failure.code === 'not_found') {
                setShown((before) =>
                  before.path === path ? { ...before, gone: true } : { path, gone: true, text: '', cut: false },
                )
              }
              // Another failure keeps what is shown; the next change reads again.
            },
          )
          .finally(() => {
            if (generation !== current.generation) return
            current.reading = false
            if (current.again) {
              current.again = false
              again(TAIL_DEBOUNCE_MS)
            }
          })
      }, delay)
    },
    [projectId, path],
  )

  // A new path starts again from nothing.
  useEffect(() => {
    const current = job.current
    current.generation += 1
    current.offset = null
    current.reading = false
    current.again = false
    if (current.timer !== null) clearTimeout(current.timer)
    current.timer = null
    schedule(0)
    return () => {
      current.generation += 1
      if (current.timer !== null) clearTimeout(current.timer)
      current.timer = null
      current.reading = false
    }
  }, [schedule])

  useEffect(() => {
    schedule(TAIL_DEBOUNCE_MS)
  }, [schedule, fileSeq, folderSeq])

  if (path === null || shown.path !== path) return { text: '', gone: false, cut: false }
  return { text: shown.text, gone: shown.gone, cut: shown.cut }
}

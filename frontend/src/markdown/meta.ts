import type { HistoryEntryView } from '../api/historyTypes'
import { isRecord } from '../files/fileScopes'

export interface Writer {
  who: string | null
  at: string | null
}

const WHO: Readonly<Record<HistoryEntryView['author']['kind'], string>> = {
  user: 'You',
  assistant: 'The Assistant',
  agent_run: 'A run',
  disk_edit: 'Edited on disk',
}

/**
 * Who wrote a file, for the meta line (R22): a file under `runs/` is "A
 * run"; else the author of the newest loaded history entry that touches the
 * path (written, or moved to it). With no such entry, nobody is named.
 */
export function writerOf(path: string, entries: readonly HistoryEntryView[]): Writer {
  if (isRecord(path)) return { who: 'A run', at: null }
  const entry = entries.find(
    (candidate) =>
      candidate.paths.includes(path) || candidate.files.some((op) => op.path === path || op.to === path),
  )
  return entry ? { who: WHO[entry.author.kind], at: entry.at } : { who: null, at: null }
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

/** "Today 14:32", "Yesterday 09:05", else the date and the time. */
export function formatWhen(iso: string, now: Date = new Date()): string {
  const at = new Date(iso)
  if (Number.isNaN(at.getTime())) return iso
  const time = at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  const day = (date: Date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
  const days = Math.round((day(now) - day(at)) / 86_400_000)
  if (days === 0) return `Today ${time}`
  if (days === 1) return `Yesterday ${time}`
  return `${at.toLocaleDateString()} ${time}`
}

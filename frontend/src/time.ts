// Times as the panels show them: local time, the 24-hour clock, English
// month names. One module, so the Files panel, the Runs panel, the Console
// and the project status say a time the same way.

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

const two = (value: number) => String(value).padStart(2, '0')

function parse(iso: string): Date | null {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? null : date
}

function sameDay(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate()
}

function dayBefore(now: Date): Date {
  const day = new Date(now)
  day.setDate(day.getDate() - 1)
  return day
}

/** "09:05:07": the time column of the Console. */
export function formatClock(iso: string): string {
  const date = parse(iso)
  return date ? `${two(date.getHours())}:${two(date.getMinutes())}:${two(date.getSeconds())}` : ''
}

/** "Today", "Yesterday", "12 Sep", or "12 Sep 2025" in another year. */
export function formatDay(iso: string, now: Date): string {
  const date = parse(iso)
  if (!date) return ''
  if (sameDay(date, now)) return 'Today'
  if (sameDay(date, dayBefore(now))) return 'Yesterday'
  const day = `${date.getDate()} ${MONTHS[date.getMonth()]}`
  return date.getFullYear() === now.getFullYear() ? day : `${day} ${date.getFullYear()}`
}

/** "10:42" today, "Yesterday 17:48", else the day as `formatDay` says it. */
export function formatWhen(iso: string, now: Date): string {
  const date = parse(iso)
  if (!date) return ''
  const time = `${two(date.getHours())}:${two(date.getMinutes())}`
  if (sameDay(date, now)) return time
  if (sameDay(date, dayBefore(now))) return `Yesterday ${time}`
  return formatDay(iso, now)
}

/** "24 Oct 09:15", or "24 Oct 2025 09:15" in another year: a moment that reads after "on" and "of". */
export function formatDateTime(iso: string, now: Date): string {
  const date = parse(iso)
  if (!date) return ''
  const day = `${date.getDate()} ${MONTHS[date.getMonth()]}`
  const year = date.getFullYear() === now.getFullYear() ? '' : ` ${date.getFullYear()}`
  return `${day}${year} ${two(date.getHours())}:${two(date.getMinutes())}`
}

/** "12 s", "4 min", "1 h 5 min". */
export function formatDuration(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000))
  if (seconds < 60) return `${seconds} s`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes} min`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest === 0 ? `${hours} h` : `${hours} h ${rest} min`
}

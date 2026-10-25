const pad = (n: number, width = 2) => String(n).padStart(width, '0')

/**
 * The date and time that a saved copy has in its name: `YYYY-MM-DD-HHMM`, in
 * the browser's local time, never UTC. The server never makes a stamp.
 */
export function localStamp(date: Date): string {
  const day = `${pad(date.getFullYear(), 4)}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
  return `${day}-${pad(date.getHours())}${pad(date.getMinutes())}`
}

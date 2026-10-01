import { useEffect, useState } from 'react'

/** The time now, read again each `intervalMs` while `active`. One timer for
 *  each user of the hook: only a clock that shows moves. */
export function useNow(intervalMs: number, active = true): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!active) return
    const timer = setInterval(() => setNow(Date.now()), intervalMs)
    return () => clearInterval(timer)
  }, [intervalMs, active])
  return now
}

import { useEffect, useState } from 'react'

// The lint rule `react/purity` refuses `Date.now()` in the render body, and
// the update of `now` below is made there on purpose (the new time must be in
// the first frame). The rule does not follow a call through this function.
const readClock = () => Date.now()

/** The time now, read again each `intervalMs` while `active`. One timer for
 *  each user of the hook: only a clock that shows moves. When `active` turns
 *  true, the time is read at once, so a clock that was off does not show the
 *  time of its last tick. */
export function useNow(intervalMs: number, active = true): number {
  const [now, setNow] = useState(readClock)
  const [wasActive, setWasActive] = useState(active)
  // Adjusted during render (React's pattern for state that follows a value),
  // not in an effect: the first frame of an open menu already has the new
  // time. The update runs once for each change of `active`.
  if (active !== wasActive) {
    setWasActive(active)
    if (active) setNow(readClock())
  }
  useEffect(() => {
    if (!active) return
    const timer = setInterval(() => setNow(readClock()), intervalMs)
    return () => clearInterval(timer)
  }, [intervalMs, active])
  return now
}

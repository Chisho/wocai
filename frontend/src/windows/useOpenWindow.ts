import { useCallback } from 'react'

import { useWindowStore } from '../store/windowStore'
import { openArea } from './placement'

/** Opens a file window (or brings its window to the front) where the
 *  layout says a new one belongs — every component's way into
 *  `windowStore.open`, which reads no layout itself. */
export function useOpenWindow(): (path: string) => void {
  const open = useWindowStore((s) => s.open)
  return useCallback((path: string) => open(path, openArea()), [open])
}

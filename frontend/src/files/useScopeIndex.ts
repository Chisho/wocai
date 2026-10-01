import { useEffect, useRef, useState } from 'react'

import { api } from '../api/client'
import { useCanvasStore } from '../store/canvasStore'
import { scopeRoots, type Scope } from './fileScopes'
import { LISTING_DEBOUNCE_MS } from './useFolderListing'

/**
 * Every file of a scope, for the search of the Files panel: the server's
 * file index of each root of the scope (at most 5,000 paths each). Read only
 * while `enabled` (a search is typed), and read again after a change in the
 * project while the search stays.
 */
export function useScopeIndex(
  projectId: string,
  scope: Scope,
  enabled: boolean,
): { paths: string[] | null; truncated: boolean } {
  const tick = useCanvasStore((s) => (enabled ? s.fileTick : 0))
  const [result, setResult] = useState<{ key: string; paths: string[]; truncated: boolean } | null>(null)
  const lastKey = useRef<string | null>(null)
  const key = `${projectId}\n${scope}`

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    const delay = lastKey.current === key ? LISTING_DEBOUNCE_MS : 0
    lastKey.current = key
    const timer = setTimeout(() => {
      Promise.all(
        scopeRoots[scope].map((root) =>
          api.fileIndex(projectId, root).catch(() => ({ root, paths: [] as string[], truncated: false })),
        ),
      ).then((indexes) => {
        if (cancelled) return
        setResult({ key, paths: indexes.flatMap((index) => index.paths), truncated: indexes.some((index) => index.truncated) })
      })
    }, delay)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [enabled, projectId, scope, key, tick])

  return result?.key === key ? { paths: result.paths, truncated: result.truncated } : { paths: null, truncated: false }
}

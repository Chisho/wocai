import { useEffect, useRef, useState } from 'react'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { scopeRoots, type Scope } from './fileScopes'
import { LISTING_DEBOUNCE_MS } from './useFolderListing'

/** The server cuts the index of each root folder (`files`, `agents`,
 *  `environment`) at 5,000 paths (`INDEX_MAX_ENTRIES`). */
export const INDEX_TRUNCATED_NOTE =
  'The list holds only the first 5,000 files of each root folder (files, agents, environment). Open the folder in VS Code to see all files.'

export interface RootsIndex {
  paths: string[]
  truncated: boolean
}

/**
 * The file index of each root, joined. A root that is not in the project
 * (404 `not_found`) has no file. Any other failure is thrown, a project that
 * is not there (404 `project_not_found`) too: an empty result must never
 * stand for a read that failed.
 */
export async function readRootIndexes(projectId: string, roots: readonly string[]): Promise<RootsIndex> {
  const indexes = await Promise.all(
    roots.map((root) =>
      api.fileIndex(projectId, root).catch((failure: unknown) => {
        if (failure instanceof ApiError && failure.code === 'not_found') return { root, paths: [] as string[], truncated: false }
        throw failure
      }),
    ),
  )
  return { paths: indexes.flatMap((index) => index.paths), truncated: indexes.some((index) => index.truncated) }
}

interface Result {
  key: string
  paths: string[] | null
  truncated: boolean
  failed: boolean
}

export interface ScopeIndex {
  paths: string[] | null
  truncated: boolean
  failed: boolean
  reload: () => void
}

/**
 * Every file of a scope, for the search of the Files panel: the server's
 * file index of each root of the scope (at most 5,000 paths each). Read only
 * while `enabled` (a search is typed), and read again after a change in the
 * project while the search stays. A failed read is `failed` and one toast for
 * a run of failures; a retry shows the loading state until it ends.
 */
export function useScopeIndex(projectId: string, scope: Scope, enabled: boolean): ScopeIndex {
  const tick = useCanvasStore((s) => (enabled ? s.fileTick : 0))
  const pushToast = useToastStore((s) => s.push)
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState<Result | null>(null)
  const lastKey = useRef<string | null>(null)
  // The key whose last read failed and was told to the user.
  const toldFailure = useRef<string | null>(null)
  const key = `${projectId}\n${scope}`

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    const delay = lastKey.current === key ? LISTING_DEBOUNCE_MS : 0
    lastKey.current = key
    const timer = setTimeout(() => {
      readRootIndexes(projectId, scopeRoots[scope]).then(
        (index) => {
          if (cancelled) return
          toldFailure.current = null
          setResult({ key, ...index, failed: false })
        },
        (failure: unknown) => {
          if (cancelled) return
          if (toldFailure.current !== key) pushToast({ kind: 'error', message: errorMessage(failure) })
          toldFailure.current = key
          setResult({ key, paths: null, truncated: false, failed: true })
        },
      )
    }, delay)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [enabled, projectId, scope, key, tick, retry, pushToast])

  const current = result?.key === key ? result : null
  return {
    paths: current?.paths ?? null,
    truncated: current?.truncated ?? false,
    failed: current?.failed ?? false,
    reload: () => {
      toldFailure.current = null
      setResult(null)
      setRetry((value) => value + 1)
    },
  }
}

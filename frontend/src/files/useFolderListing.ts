import { useEffect, useRef, useState } from 'react'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { FolderListing } from '../api/types'
import { childChangeSeq, folderChangeSeq, useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'

/** A burst of writes (a run, an import) makes one read of the folder. */
export const LISTING_DEBOUNCE_MS = 250

/** The server cuts a folder listing at 5,000 entries (`INDEX_MAX_ENTRIES`). */
export const LISTING_TRUNCATED_NOTE = 'This folder holds more than 5,000 items. The list shows the first 5,000. Open the folder in VS Code to see all files.'

interface Result {
  key: string
  listing: FolderListing | null
  missing: boolean
  failed: boolean
}

export interface FolderState {
  listing: FolderListing | null
  /** The folder is not there (404): it was deleted, or not made yet. */
  missing: boolean
  failed: boolean
  reload: () => void
}

/** Which changes read a folder again: a change at any depth below it
 *  (`deep`, the folder the panel shows), or only a change of its direct
 *  children (`children`, a node of the folder tree, which shows only the
 *  sub-folders). */
export type Watch = 'deep' | 'children'

/**
 * One folder of the project, read again after each change under it. The
 * last listing stays on the screen while the next one loads, so the panel
 * does not flash. The first read of a folder goes at once; a read after a
 * change waits 250 ms. A read that fails pushes one toast for a run of
 * failures, not one for each read.
 */
export function useFolderListing(projectId: string, folder: string, watch: Watch = 'deep'): FolderState {
  const changes = useCanvasStore(watch === 'deep' ? folderChangeSeq(folder) : childChangeSeq(folder))
  const pushToast = useToastStore((s) => s.push)
  const [tick, setTick] = useState(0)
  const [result, setResult] = useState<Result | null>(null)
  const lastKey = useRef<string | null>(null)
  // The folder whose last read failed and was told to the user.
  const toldFailure = useRef<string | null>(null)
  const key = `${projectId}\n${folder}`

  useEffect(() => {
    let cancelled = false
    const delay = lastKey.current === key ? LISTING_DEBOUNCE_MS : 0
    lastKey.current = key
    const timer = setTimeout(() => {
      api.listFolder(projectId, folder).then(
        (listing) => {
          if (cancelled) return
          toldFailure.current = null
          setResult({ key, listing, missing: false, failed: false })
        },
        (failure: unknown) => {
          if (cancelled) return
          if (failure instanceof ApiError && failure.status === 404) {
            toldFailure.current = null
            setResult({ key, listing: null, missing: true, failed: false })
            return
          }
          if (toldFailure.current !== key) pushToast({ kind: 'error', message: errorMessage(failure) })
          toldFailure.current = key
          setResult((previous) => ({
            key,
            listing: previous?.key === key ? previous.listing : null,
            missing: false,
            failed: true,
          }))
        },
      )
    }, delay)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [projectId, folder, key, changes, tick, pushToast])

  const current = result?.key === key ? result : null
  return {
    listing: current?.listing ?? null,
    missing: current?.missing ?? false,
    failed: current?.failed ?? false,
    // A retry shows the loading state, not the old failure.
    reload: () => {
      toldFailure.current = null
      setResult((previous) => (previous?.failed ? null : previous))
      setTick((value) => value + 1)
    },
  }
}

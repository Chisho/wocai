import { useCallback, useEffect, useRef, useState } from 'react'
import type { DockviewApi } from 'dockview-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ProjectLayout } from '../api/userTypes'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'
import { restoreLayout } from './dockLayout'

export const LAYOUT_SAVE_DEBOUNCE_MS = 500

const READ_FAILED_MESSAGE =
  'The saved layout cannot be read now. Wocai does not save layout changes until it can read it again.'

/**
 * The shell's layout, kept on the server for this user and project (R1,
 * `/me/layouts/{project}`): loaded when the shell is ready, saved 500 ms
 * after the last change (a panel moved, resized, opened or closed, or the
 * Palette mode changed), and saved at once if one is waiting when the shell
 * goes away. A layout equal to the last one sent is not sent again. The
 * server answers "no layout" (none kept, or the file is not valid) with a
 * null layout; dockview that cannot use a layout gets the default too (RF4).
 * When the read itself fails (a network or server error), the default opens
 * but nothing is saved: the good saved layout is still on the server, and a
 * save would replace it with the default. The read is tried again on the next
 * change (after the debounce, so a burst of changes is one read); once it
 * answers, a saved layout is opened and no layout lets the saves start.
 * `reset()` is "Reset layout": it forgets the saved layout and opens the
 * default.
 */
export function useLayoutPersistence(
  projectId: string,
  dock: DockviewApi | null,
): { ready: boolean; reset(): Promise<void> } {
  const [loaded, setLoaded] = useState<{ dock: DockviewApi; projectId: string } | null>(null)
  const ready = loaded !== null && loaded.dock === dock && loaded.projectId === projectId
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const lastSent = useRef<string | null>(null)
  // True from a failed read until a read answers: no save in between.
  const readFailed = useRef(false)
  const retrying = useRef(false)
  // Counts the loads: an answer to a read that started under an earlier
  // load (another project, or another dock) is ignored.
  const epoch = useRef(0)
  const pushToast = useToastStore((s) => s.push)

  const snapshot = useCallback(
    (): ProjectLayout | null =>
      dock ? { dockview: { ...dock.toJSON() }, palette: useShellStore.getState().paletteMode } : null,
    [dock],
  )

  const saveNow = useCallback(() => {
    if (readFailed.current) return
    const layout = snapshot()
    if (!layout) return
    const text = JSON.stringify(layout)
    if (text === lastSent.current) return
    lastSent.current = text
    api.putLayout(projectId, layout).catch((failure: unknown) => {
      lastSent.current = null
      pushToast({ kind: 'error', message: `Wocai could not keep the layout: ${errorMessage(failure)}` })
    })
  }, [projectId, snapshot, pushToast])

  useEffect(() => {
    if (!dock) return
    let cancelled = false
    epoch.current += 1
    api.getLayout(projectId).then(
      (view) => {
        if (cancelled) return
        readFailed.current = false
        restoreLayout(dock, view.layout)
        lastSent.current = JSON.stringify(snapshot())
        setLoaded({ dock, projectId })
      },
      () => {
        if (cancelled) return
        readFailed.current = true
        restoreLayout(dock, null)
        lastSent.current = null
        setLoaded({ dock, projectId })
        pushToast({ kind: 'error', message: READ_FAILED_MESSAGE })
      },
    )
    return () => {
      cancelled = true
      epoch.current += 1
      retrying.current = false
    }
  }, [projectId, dock, snapshot, pushToast])

  // After a failed read: read again. A saved layout is the server's, so it
  // opens (the change that was waiting is dropped); with none, the saves start.
  const retryRead = useCallback(() => {
    if (!dock || retrying.current) return
    retrying.current = true
    const started = epoch.current
    api.getLayout(projectId).then(
      (view) => {
        if (epoch.current !== started) return
        retrying.current = false
        readFailed.current = false
        if (view.layout) {
          restoreLayout(dock, view.layout)
          lastSent.current = JSON.stringify(snapshot())
        } else {
          saveNow()
        }
      },
      () => {
        if (epoch.current === started) retrying.current = false
      },
    )
  }, [projectId, dock, snapshot, saveNow])

  useEffect(() => {
    if (!dock || !ready) return
    const schedule = () => {
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => {
        timer.current = null
        if (readFailed.current) retryRead()
        else saveNow()
      }, LAYOUT_SAVE_DEBOUNCE_MS)
    }
    const layoutChanges = dock.onDidLayoutChange(schedule)
    const paletteChanges = useShellStore.subscribe((state, previous) => {
      if (state.paletteMode !== previous.paletteMode) schedule()
    })
    return () => {
      layoutChanges.dispose()
      paletteChanges()
      if (timer.current) {
        clearTimeout(timer.current)
        timer.current = null
        saveNow()
      }
    }
  }, [dock, ready, saveNow, retryRead])

  const reset = useCallback(async () => {
    if (!dock) return
    if (timer.current) {
      clearTimeout(timer.current)
      timer.current = null
    }
    try {
      await api.deleteLayout(projectId)
      readFailed.current = false
    } catch (failure) {
      pushToast({ kind: 'error', message: `Wocai could not forget the saved layout: ${errorMessage(failure)}` })
    }
    restoreLayout(dock, null)
    lastSent.current = JSON.stringify(snapshot())
  }, [projectId, dock, snapshot, pushToast])

  return { ready, reset }
}

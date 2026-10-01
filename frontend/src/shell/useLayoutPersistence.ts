import { useCallback, useEffect, useRef, useState } from 'react'
import type { DockviewApi } from 'dockview-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ProjectLayout } from '../api/userTypes'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'
import { restoreLayout } from './dockLayout'

export const LAYOUT_SAVE_DEBOUNCE_MS = 500

/**
 * The shell's layout, kept on the server for this user and project (R1,
 * `/me/layouts/{project}`): loaded when the shell is ready, saved 500 ms
 * after the last change (a panel moved, resized, opened or closed, or the
 * Palette mode changed), and saved at once if one is waiting when the shell
 * goes away. A layout equal to the last one sent is not sent again. A layout
 * the server cannot read, or dockview cannot use, opens the default layout
 * (RF4). `reset()` is "Reset layout": it forgets the saved layout and opens
 * the default.
 */
export function useLayoutPersistence(
  projectId: string,
  dock: DockviewApi | null,
): { ready: boolean; reset(): Promise<void> } {
  const [loaded, setLoaded] = useState<{ dock: DockviewApi; projectId: string } | null>(null)
  const ready = loaded !== null && loaded.dock === dock && loaded.projectId === projectId
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const lastSent = useRef<string | null>(null)
  const pushToast = useToastStore((s) => s.push)

  const snapshot = useCallback(
    (): ProjectLayout | null =>
      dock ? { dockview: { ...dock.toJSON() }, palette: useShellStore.getState().paletteMode } : null,
    [dock],
  )

  const saveNow = useCallback(() => {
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
    api
      .getLayout(projectId)
      .then(
        (view) => view.layout,
        () => null,
      )
      .then((layout) => {
        if (cancelled) return
        restoreLayout(dock, layout)
        lastSent.current = JSON.stringify(snapshot())
        setLoaded({ dock, projectId })
      })
    return () => {
      cancelled = true
    }
  }, [projectId, dock, snapshot])

  useEffect(() => {
    if (!dock || !ready) return
    const schedule = () => {
      if (timer.current) clearTimeout(timer.current)
      timer.current = setTimeout(() => {
        timer.current = null
        saveNow()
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
  }, [dock, ready, saveNow])

  const reset = useCallback(async () => {
    if (!dock) return
    if (timer.current) {
      clearTimeout(timer.current)
      timer.current = null
    }
    try {
      await api.deleteLayout(projectId)
    } catch (failure) {
      pushToast({ kind: 'error', message: `Wocai could not forget the saved layout: ${errorMessage(failure)}` })
    }
    restoreLayout(dock, null)
    lastSent.current = JSON.stringify(snapshot())
  }, [projectId, dock, snapshot, pushToast])

  return { ready, reset }
}

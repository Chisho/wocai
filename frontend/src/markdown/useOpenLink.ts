import { useCallback } from 'react'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import { useFilesStore } from '../files/filesStore'
import { useCanvasStore } from '../store/canvasStore'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'
import { focusLinkedWindow } from '../windows/focusWindow'
import { useOpenWindow } from '../windows/useOpenWindow'

/** The listing answers 404 `not_found` for a path that is not a folder, and
 *  400 for a folder outside the three scopes (`runs/<id>`, say): both are
 *  files, as far as a link goes. A 404 `project_not_found` says nothing about
 *  the target: the project is not there. */
function notAListedFolder(failure: unknown): boolean {
  return failure instanceof ApiError && (failure.status === 400 || failure.code === 'not_found')
}

/**
 * What a click on a project link of a Markdown text does. A folder opens in
 * the Files panel (the panel shows if it is closed). A file opens in a file
 * window, and that window takes the keyboard focus, so the first Escape
 * closes it and not the window that holds the link.
 *
 * File or folder: the server lists the target. A folder answers. A 404
 * `not_found` or a 400 means that the target is not a listed folder, and its
 * file window then shows the file's own error. Any other failure (the
 * network, a 5xx, a project that is not there) says nothing about the
 * target: a toast tells it and nothing opens. One rule for
 * every link; a trailing slash is not needed. An answer that comes after the
 * user left the project is dropped.
 */
export function useOpenLink(projectId: string): (path: string) => void {
  const openWindow = useOpenWindow()
  const openFolder = useFilesStore((s) => s.openFolder)
  const openPanel = useShellStore((s) => s.openPanel)
  const pushToast = useToastStore((s) => s.push)
  return useCallback(
    (path: string) => {
      const clickedIn = useCanvasStore.getState().projectId
      const stillHere = () => useCanvasStore.getState().projectId === clickedIn
      api.listFolder(projectId, path).then(
        () => {
          if (!stillHere()) return
          openFolder(path)
          openPanel('files')
        },
        (failure: unknown) => {
          if (!stillHere()) return
          if (notAListedFolder(failure)) {
            openWindow(path)
            // The window mounts in the next commit.
            requestAnimationFrame(() => focusLinkedWindow(path))
            return
          }
          pushToast({ kind: 'error', message: errorMessage(failure) })
        },
      )
    },
    [projectId, openWindow, openFolder, openPanel, pushToast],
  )
}

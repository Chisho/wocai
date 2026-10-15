import { useCallback } from 'react'

import { api } from '../api/client'
import { useFilesStore } from '../files/filesStore'
import { useShellStore } from '../store/shellStore'
import { focusWindow } from '../windows/focusWindow'
import { useOpenWindow } from '../windows/useOpenWindow'

/**
 * What a click on a project link of a Markdown text does. A folder opens in
 * the Files panel (the panel shows if it is closed). A file opens in a file
 * window, and that window takes the keyboard focus, so the first Escape
 * closes it and not the window that holds the link.
 *
 * File or folder: the server lists the target. A folder answers, a file (or
 * a path that is not there) does not, and its window then shows the file's
 * own error. This is one rule for every link; a trailing slash is not needed.
 */
export function useOpenLink(projectId: string): (path: string) => void {
  const openWindow = useOpenWindow()
  const openFolder = useFilesStore((s) => s.openFolder)
  const openPanel = useShellStore((s) => s.openPanel)
  return useCallback(
    (path: string) => {
      api.listFolder(projectId, path).then(
        () => {
          openFolder(path)
          openPanel('files')
        },
        () => {
          openWindow(path)
          // The window mounts in the next commit.
          requestAnimationFrame(() => focusWindow(path))
        },
      )
    },
    [projectId, openWindow, openFolder, openPanel],
  )
}

/** Splits a path on `/` and drops empty, `.` and `..` segments — never
 *  resolves against a parent, just refuses to carry one into the link. */
function segments(path: string): string[] {
  return path.split('/').filter((segment) => segment !== '' && segment !== '.' && segment !== '..')
}

/**
 * "Open in VS Code" (SPEC §4, §10; CR-005 delta 4). The container sees
 * /data/projects; the host path is the one setting that maps it back. The
 * scheme is fixed here, the setting is placed after it, so no value of the
 * setting can change what the link does; every segment — the host path's
 * included — is percent-encoded, so a `#` or `?` typed into the host
 * projects path setting cannot truncate the link into a fragment or a
 * query. The one exception is a Windows drive letter's colon (`D:`), kept
 * literal on the host path's first segment only, so the link still opens on
 * Windows. `relpath` and `projectId` are always project-relative paths the
 * server named (a NodeView.path, a run folder, a project id) — never free
 * text — but `.`/`..` segments are dropped from both anyway, defense in
 * depth against a path that slipped past the server unresolved.
 */
export function vscodeFileUrl(hostProjectsPath: string, projectId: string, relpath = ''): string {
  const hostSegments = segments(hostProjectsPath.replace(/\\/g, '/')).map((segment, i) => {
    const encoded = encodeURIComponent(segment)
    return i === 0 ? encoded.replace(/%3A/g, ':') : encoded
  })
  const parts = [...segments(projectId), ...segments(relpath)].map(encodeURIComponent)
  return `vscode://file/${hostSegments.join('/')}/${parts.join('/')}`
}

/** Whether a host projects path setting counts as set: a value that is only
 *  whitespace is treated as unset, the same as `null` (OpenInVsCode). A type
 *  guard so a caller can use it to narrow `string | null` to `string`. */
export function hasHostPath(value: string | null): value is string {
  return value !== null && value.trim() !== ''
}

/**
 * Why a host projects path is not acceptable yet (D12, SPEC §10): checked
 * before OpenInVsCode's inline dialog saves it. Blank (or whitespace-only,
 * the same rule `hasHostPath` uses) is refused outright; anything else must
 * at least look absolute — a POSIX path starting with `/`, or a Windows path
 * starting with a drive letter (`D:\`, `D:/`) — since a relative path can
 * never name a real folder on the host. This is the only validation there
 * is: the backend does not further check the setting, it only stores it and
 * this component builds a link from it.
 */
export function hostPathProblem(value: string): string | null {
  const trimmed = value.trim()
  if (!trimmed) return 'Enter the host projects path.'
  if (!/^\//.test(trimmed) && !/^[A-Za-z]:[\\/]/.test(trimmed)) {
    return 'Enter an absolute path, e.g. D:\\Wocai\\projects or /home/you/wocai/projects.'
  }
  return null
}

/**
 * Opens a `vscode://file/…` link the same way a real `<a href>` click
 * already does, for the one moment (OpenInVsCode's ask-once dialog) where
 * there is no such anchor for the user to have clicked: the link can only be
 * built once Save has round-tripped the host path through the server. A
 * throwaway anchor's own `.click()` keeps this identical to every other
 * "Open in VS Code" button instead of inventing a second way to leave the
 * page (`window.location`, a popup) with its own edge cases. The anchor is
 * put in the document for the click and taken out after it: a browser may
 * refuse to follow a click on an anchor that is in no document at all.
 */
export function openVscodeLink(url: string): void {
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.hidden = true
  document.body.append(anchor)
  try {
    anchor.click()
  } finally {
    anchor.remove()
  }
}

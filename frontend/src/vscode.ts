/** Splits a path on `/` and drops empty, `.` and `..` segments — never
 *  resolves against a parent, just refuses to carry one into the link. */
function segments(path: string): string[] {
  return path.split('/').filter((segment) => segment !== '' && segment !== '.' && segment !== '..')
}

/** The UTF-8 bytes of `value` as lowercase hex: the form the Dev Containers
 *  extension reads after `attached-container+`. */
function hex(value: string): string {
  return Array.from(new TextEncoder().encode(value), (byte) => byte.toString(16).padStart(2, '0')).join('')
}

/** Where the app runs: the container to attach to, and the projects root as
 *  the container sees it (`GET /api/runtime`). One object, so a later field
 *  (a remote Docker host) joins it with no change to the callers. */
export interface VscodeTarget {
  containerName: string
  projectsRoot: string
}

export type PathKind = 'file' | 'folder'

/**
 * "Open in VS Code" (SPEC §4, Phase 8A): a link that opens the path inside
 * the running container through the Dev Containers extension. VS Code opens
 * a `vscode-remote` path as a file only when it ends with `:<line>`, and as
 * a folder otherwise — so a file gets `:1` and a folder gets nothing. Every
 * segment is percent-encoded, so a `#` or `?` in a name cannot cut the link
 * into a fragment or a query. `projectId` and `relpath` are paths the server
 * named; `.`/`..` segments are dropped anyway, defense in depth.
 */
export function vscodeUrl(target: VscodeTarget, projectId: string, relpath: string, kind: PathKind): string {
  const parts = [...segments(target.projectsRoot), ...segments(projectId), ...segments(relpath)].map(
    encodeURIComponent,
  )
  const suffix = kind === 'file' ? ':1' : ''
  return `vscode://vscode-remote/attached-container+${hex(target.containerName)}/${parts.join('/')}${suffix}`
}

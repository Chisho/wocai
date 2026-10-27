/** Splits a path on `\` and `/` and drops empty, `.` and `..` segments —
 *  never resolves against a parent, just refuses to carry one into the link. */
function segments(path: string): string[] {
  return path.split(/[\\/]/).filter((segment) => segment !== '' && segment !== '.' && segment !== '..')
}

const DRIVE = /^[A-Za-z]:$/

/** A UNC path (`\\server\share\…`): what `resolve()` can give for a
 *  mapped network drive. */
const UNC = /^[\\/]{2}[^\\/]/

/**
 * "Open in VS Code" (SPEC §4, copilot-local design §6): a `vscode://file/`
 * link that opens a file or a folder on this computer. The path is absolute
 * (`D:\Wocai\projects\demo\files\a.csv`); the link has forward slashes, keeps
 * the drive as it is (`D:`), and percent-encodes every other segment, so a
 * space, a `#` or a `?` in a name cannot cut the link into a fragment or a
 * query. A UNC path keeps its two leading slashes
 * (`vscode://file//server/share/…`), and its server and share are encoded
 * as every other segment. `.`/`..` segments are dropped, defense in depth:
 * the server named every part of the path.
 */
export function vscodeFileLink(absPath: string): string {
  const parts = segments(absPath).map((segment, index) =>
    index === 0 && DRIVE.test(segment) ? segment : encodeURIComponent(segment),
  )
  return `vscode://file/${UNC.test(absPath) ? '/' : ''}${parts.join('/')}`
}

/** The absolute path of `relpath` in project `projectId`, from the projects
 *  root that the server gives (`GET /api/runtime`). `relpath` '' names the
 *  project folder. */
export function projectPath(projectsRoot: string, projectId: string, relpath: string): string {
  return [projectsRoot, projectId, relpath].filter((part) => part !== '').join('/')
}

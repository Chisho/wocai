import { useAppStore } from '../store/appStore'
import { vscodeUrl, type PathKind } from '../vscode'

/**
 * "Open in VS Code" (SPEC §4, Phase 8A): a plain `<a href="vscode://…">`
 * into the running container — the browser's own click handling, nothing
 * programmatic. There is no setting: the backend names the container
 * (`GET /api/runtime`). When the app does not run in Docker, or the runtime
 * has not loaded, the label shows disabled with the reason as its title.
 */
export function OpenInVsCode({
  projectId,
  relpath = '',
  kind,
  label = 'Open in VS Code',
}: {
  projectId: string
  relpath?: string
  kind: PathKind
  label?: string
}) {
  const runtime = useAppStore((s) => s.runtime)
  if (!runtime?.container_name) {
    return (
      <span
        className="vscode-link vscode-link-disabled"
        aria-disabled="true"
        title="Open in VS Code needs the app to run in Docker"
      >
        {label}
      </span>
    )
  }
  const target = { containerName: runtime.container_name, projectsRoot: runtime.projects_root }
  return (
    <a className="vscode-link" href={vscodeUrl(target, projectId, relpath, kind)} title={relpath || projectId}>
      {label}
    </a>
  )
}

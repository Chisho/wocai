import { useAppStore } from '../store/appStore'
import { projectPath, vscodeFileLink } from '../vscode'

/**
 * "Open in VS Code" (SPEC §4, copilot-local design §6): a plain
 * `<a href="vscode://file/…">` to the file or folder on this computer — the
 * browser's own click handling, nothing programmatic. There is no setting:
 * the backend names the projects root (`GET /api/runtime`). Until the
 * runtime has loaded, the label shows disabled with the reason as its title.
 */
export function OpenInVsCode({
  projectId,
  relpath = '',
  label = 'Open in VS Code',
}: {
  projectId: string
  relpath?: string
  label?: string
}) {
  const runtime = useAppStore((s) => s.runtime)
  if (!runtime) {
    return (
      <span
        className="vscode-link vscode-link-disabled"
        aria-disabled="true"
        title="Open in VS Code is not ready: the app has not read where the projects are"
      >
        {label}
      </span>
    )
  }
  return (
    <a
      className="vscode-link"
      href={vscodeFileLink(projectPath(runtime.projects_root, projectId, relpath))}
      title={relpath || projectId}
    >
      {label}
    </a>
  )
}

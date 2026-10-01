import { useState, type FormEvent } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { NodeView } from '../api/types'
import type { SectionId } from '../settings/SettingsSheet'
import { useCanvasStore } from '../store/canvasStore'
import { useToastStore } from '../store/toastStore'
import { OpenInVsCode } from '../vscode/OpenInVsCode'
import { useOpenWindow } from '../windows/useOpenWindow'
import { AgentSettings } from './AgentSettings'
import { displayPathFor, primaryFilePath, vscodeKindFor } from './displayPath'
import { OutputPin } from './OutputPin'

/**
 * Reconcile controls for a node whose backing file vanished from disk
 * (SPEC §12/§14: "a one-click reconcile offers to drop the node or re-point
 * it"). "One-click" is why neither action asks for confirmation the way
 * Canvas.tsx's node-delete does — the file is already gone, so dropping the
 * node cannot lose anything, and re-pointing is reversible (repoint again).
 * Used both for a top-level selected node and for a stage, which can go
 * missing independently of its owning agent and is selected the same way any
 * other object is (D1: clicking its row on the canvas).
 */
function MissingReconcile({ projectId, node }: { projectId: string; node: NodeView }) {
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const pushToast = useToastStore((s) => s.push)
  const [path, setPath] = useState(node.path)

  const remove = () => {
    // Non-destructive by default (SPEC §12): the file is already gone here,
    // so there is nothing left to delete — this only drops the dangling
    // canvas reference. `api.removeNode`'s own default (`deleteBacking =
    // false`) is exactly right and is never overridden from this control.
    api
      .removeNode(projectId, node.id)
      .then((res) => replaceFromServer(res.project))
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  const repoint = (event: FormEvent) => {
    event.preventDefault()
    // A patch carries a position or a path, never both — the backend
    // (`patch_node`'s `NodePatch`) now refuses a both-fields patch with a
    // 400 rather than choosing for you. Sending only `path` here keeps this
    // call site unambiguous by construction.
    api
      .patchNode(projectId, node.id, { path })
      .then((res) => replaceFromServer(res.project))
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  return (
    <div className="inspector-missing">
      <p>The backing file for this node is gone from disk:</p>
      <code className="inspector-missing-path">{node.path}</code>
      <div className="inspector-missing-actions">
        <button type="button" onClick={remove}>
          Remove node
        </button>
      </div>
      <form className="inspector-repoint" onSubmit={repoint}>
        <label htmlFor={`repoint-${node.id}`}>Re-point to</label>
        <input
          id={`repoint-${node.id}`}
          value={path}
          onChange={(event) => setPath(event.target.value)}
        />
        <button type="submit" disabled={!path.trim()}>
          Re-point…
        </button>
      </form>
    </div>
  )
}

/**
 * An agent whose `agent.json` does not parse or validate (the project view's
 * `template_error`): its Outputs cannot be derived, and its settings cannot
 * load, until the file is fixed — said here in words, with the server's
 * reason and the one file to open, in place of `AgentSettings`. Drawn as the
 * same error card as a missing backing file; a labelled region, not an
 * alert — it is the state of the selection, not news.
 */
function TemplateError({ agent, reason }: { agent: NodeView; reason: string }) {
  const openWindow = useOpenWindow()
  return (
    <section className="inspector-missing" aria-label="Settings file error">
      <p>This agent's settings file cannot be read, so it has no Outputs.</p>
      <code className="inspector-missing-path">{reason}</code>
      <div className="inspector-missing-actions">
        <button type="button" onClick={() => openWindow(`${agent.path}/agent.json`)}>
          Open agent.json
        </button>
      </div>
    </section>
  )
}

/**
 * The selected object's header (D9, SPEC §4): name, type, path, status, an
 * Open button (a file window, D8) and "Open in VS Code" — the whole of what
 * every object type shares, before any type-specific summary below it.
 * `displayPathFor` is the folder/file VS Code opens (an agent's or a stage's
 * own folder); `primaryFilePath` is the actual file the window opens (its
 * `soul.md`/`rules.md`) — the same distinction `AgentNode.tsx`'s double-click
 * makes.
 */
function ObjectHeader({ projectId, node }: { projectId: string; node: NodeView }) {
  const openWindow = useOpenWindow()
  const headerPath = displayPathFor(node)
  const filePath = primaryFilePath(node)

  return (
    <div className="inspector-header">
      <div className="inspector-label">{node.label}</div>
      <div className="inspector-meta">
        <span className="inspector-type">{node.type}</span>
        <span className={`inspector-status inspector-status-${node.status}`}>{node.status}</span>
      </div>
      {headerPath ? (
        <code className="inspector-path">{headerPath}</code>
      ) : (
        <span className="inspector-path inspector-path-empty">not produced yet</span>
      )}
      <div className="inspector-header-actions">
        {filePath ? (
          <button type="button" className="link" onClick={() => openWindow(filePath)}>
            Open
          </button>
        ) : (
          <span className="vscode-link vscode-link-disabled" title="Not produced yet — there is nothing to open">
            Open
          </span>
        )}
        {headerPath ? (
          <OpenInVsCode projectId={projectId} relpath={headerPath} kind={vscodeKindFor(node.type)} label="VS Code" />
        ) : (
          <span className="vscode-link vscode-link-disabled" title="Not produced yet — there is nothing to open">
            VS Code
          </span>
        )}
      </div>
    </div>
  )
}

/**
 * The selected object's summary (D9, SPEC §4): name, type, path, status, its
 * settings for an agent, and its run history through `AgentSettings`.
 * Content itself — `soul.md`, `rules.md`, a script, an Output's resolved
 * file — no longer renders here; it opens in a file window (D8) through the
 * header's Open button, a stage/output row's double-click, or any of the
 * other open paths (stage outputs, the unplaced tray, run links).
 */
export function Inspector({
  projectId,
  onOpenSettings,
}: {
  projectId: string
  onOpenSettings: (section?: SectionId) => void
}) {
  const nodes = useCanvasStore((s) => s.nodes)
  const selectedNodeId = useCanvasStore((s) => s.selectedNodeId)
  const node = nodes.find((n) => n.id === selectedNodeId) ?? null

  if (!node) {
    return (
      <aside className="inspector">
        <div className="inspector-empty">Select a node to inspect it.</div>
      </aside>
    )
  }

  return (
    <aside className="inspector" key={node.id}>
      <ObjectHeader projectId={projectId} node={node} />

      {node.type === 'output' ? (
        // `OutputPin` is both the pin control and, below it, what decides
        // whether there is a resolved run file to say anything more about.
        <>
          <OutputPin projectId={projectId} node={node} />
          {node.status === 'missing' ? (
            <div className="inspector-missing">
              <p>The pinned run — or its file — is gone from disk.</p>
              <code className="inspector-missing-path">{node.pin}</code>
            </div>
          ) : !node.resolved_path ? (
            // SPEC §2: a pre-run Output is a legitimate placeholder, not an
            // error — there is nothing on disk to read yet.
            <div className="inspector-placeholder">
              Not produced yet — no succeeded run has written this file. It resolves to the newest succeeded run that does, unless pinned to one.
            </div>
          ) : null}
        </>
      ) : node.status === 'missing' ? (
        <MissingReconcile projectId={projectId} node={node} />
      ) : node.type === 'agent' ? (
        // An agent's settings — model, budgets, output template — are what a
        // user comes to this pane for; its `soul.md` opens in a window
        // instead (the header's Open button). Its stages (D1) render on the
        // canvas card itself, not here.
        // A settings file the server cannot read has nothing to show in
        // AgentSettings but a second failure: the card names the one problem.
        node.template_error ? (
          <TemplateError agent={node} reason={node.template_error} />
        ) : (
          <AgentSettings projectId={projectId} agent={node} onOpenSettings={onOpenSettings} />
        )
      ) : null}
    </aside>
  )
}

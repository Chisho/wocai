import { useCallback, useMemo, useState } from 'react'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { AgentSettingsView, RunView } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { outputsOf, templateFromOutputNodes } from '../canvas/outputs'
import { RunLinks } from '../runs/RunLinks'
import { ScriptDetail } from '../runs/ScriptDetail'
import type { SectionId } from '../settings/SettingsSheet'
import { StageTimeline } from '../runs/StageTimelineView'
import { LoadFailed } from '../shell/LoadFailed'
import { useLoad } from '../shell/useLoad'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { runsForAgent, spendLabel, stageSummary, useRunStore } from '../store/runStore'
import { useShellStore } from '../store/shellStore'
import { useToastStore } from '../store/toastStore'
import { budgetsPatch, modelPatch } from './agentSettingsForm'
import { OutputsEditor } from './OutputsEditor'

const BUDGET_FIELDS = [
  { key: 'stage_token_budget', label: 'Stage token budget' },
  { key: 'max_iterations', label: 'Max loop iterations' },
] as const

export function AgentSettings({
  projectId,
  agent,
  onOpenSettings,
}: {
  projectId: string
  agent: NodeView
  onOpenSettings: (section?: SectionId) => void
}) {
  // An agent node's path is always `agents/<slug>`; the run and settings
  // routes take the slug, the store keys runs by the full path.
  const slug = agent.path.split('/')[1]
  const runs = useRunStore((s) => s.runs)
  const upsertRun = useRunStore((s) => s.upsertRun)
  const nodes = useCanvasStore((s) => s.nodes)
  const replaceFromServer = useCanvasStore((s) => s.replaceFromServer)
  const models = useAppStore((s) => s.models)
  const defaults = useAppStore((s) => s.settings?.defaults ?? null)
  const pushToast = useToastStore((s) => s.push)
  const openPanel = useShellStore((s) => s.openPanel)
  // Inline form validation only (D13a) — a budget typed below zero never
  // reaches the server, so it has no ApiError to show through the toast.
  const [validation, setValidation] = useState<string | null>(null)

  const load = useCallback(
    () =>
      Promise.all([api.getAgentSettings(projectId, slug), api.listAgentRuns(projectId, slug)]).then(
        ([agentSettings, runList]) => {
          // Upsert, not replaceRuns: this is one agent's slice of a store that
          // holds every agent's runs, and replacing would delete the rest.
          runList.runs.forEach(upsertRun)
          return agentSettings
        },
      ),
    [projectId, slug, upsertRun],
  )
  const onLoadError = useCallback(
    (failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }),
    [pushToast],
  )
  // `setSettings` changes a loaded pane only: `saveField`'s re-fetch after a
  // refused save must never blank a pane the initial load already filled in.
  // Loaded again when the agent's `template_error` changes: `agent.json`
  // was broken or fixed in VS Code, by the Assistant or by an undo.
  const { state, retry, set: setSettings } = useLoad(load, {
    onError: onLoadError,
    reloadOn: agent.template_error,
  })
  const settings = state.status === 'ready' ? state.value : null

  // Both kinds (Phase 8C): this list is where a run is deleted (SPEC §7),
  // a script run too.
  const mine = useMemo(() => runsForAgent(runs, agent.path, { kind: 'any' }), [runs, agent.path])
  // The current output template, read off the canvas view's own derived
  // Output rows (D2) rather than this pane's one-time settings fetch —
  // TASK-056b: kept in step by every `canvas.changed` frame (the Assistant,
  // a hand edit, or this editor's own save), so `OutputsEditor` always has a
  // live baseline to reseed from or flag a conflict against, never a copy
  // that can only go stale until this whole pane remounts.
  const liveOutputs = useMemo(() => templateFromOutputNodes(outputsOf(nodes, agent.id)), [nodes, agent.id])
  // Agent runs only: a live script run does not block an agent run.
  const live = mine.find((run) => run.kind === 'agent' && (run.status === 'running' || run.status === 'pending'))

  // A narrow PATCH only (D2's partial-merge design): `patch` carries exactly
  // the field(s) this one edit changed — `modelPatch`/`budgetsPatch` below
  // build it — never the whole `AgentSettingsView`, and in particular never
  // `outputs`, which `OutputsEditor` owns entirely on its own. Sending the
  // whole object here would silently overwrite an output-template (or
  // model/budget) change made elsewhere — the Assistant, VS Code, the
  // watcher, or another pane — since this pane last loaded.
  const saveField = (patch: Partial<AgentSettingsView>) => {
    setSettings((current) => ({ ...current, ...patch }))
    api
      .updateAgentSettings(projectId, slug, patch)
      .then((res) => replaceFromServer(res.project))
      .catch((failure) => {
        pushToast({ kind: 'error', message: errorMessage(failure) })
        // Snap back only the field(s) THIS call sent — never the whole pane.
        // The server is authoritative (SPEC §12) for those fields; anything
        // else cached here (`outputs`) is not this call's business to touch,
        // refused or not.
        const keys = Object.keys(patch) as (keyof AgentSettingsView)[]
        api
          .getAgentSettings(projectId, slug)
          .then((fresh) =>
            setSettings((current) => ({ ...current, ...Object.fromEntries(keys.map((key) => [key, fresh[key]])) })),
          )
          .catch(() => {})
      })
  }

  const commitBudget = (key: (typeof BUDGET_FIELDS)[number]['key'], raw: string) => {
    if (!settings) return
    const trimmed = raw.trim()
    const value = trimmed === '' ? null : Number(trimmed)
    if (value !== null && (!Number.isInteger(value) || value <= 0)) {
      setValidation('A budget must be a whole number above zero, or blank to use the app default (no limit unless set).')
      return
    }
    setValidation(null)
    saveField(budgetsPatch(settings.budgets, key, value))
  }

  const act = (call: Promise<RunView>) => {
    call.then(upsertRun).catch((failure) => {
      pushToast({ kind: 'error', message: errorMessage(failure) })
      // Phase 8C: the environment could not be made ready for the run. Its
      // state and its failed log are in the Environment panel.
      if (failure instanceof ApiError && failure.code === 'environment_not_ready') openPanel('environment')
    })
  }

  const removeRun = (runId: string) => {
    // SPEC §7: files written by a run are records of something that happened
    // and are not undoable — deleting a run is the explicit escape hatch, so
    // it asks first, the way every other destructive canvas action does.
    if (!window.confirm(`Delete run ${runId} and its whole folder? This cannot be undone.`)) return
    api
      .deleteRun(projectId, slug, runId)
      .then((res) => {
        replaceFromServer(res.project)
        return api.listRuns(projectId)
      })
      .then((result) => useRunStore.getState().replaceRuns(result.runs))
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }

  if (state.status === 'failed') return <LoadFailed what="this agent's settings" onRetry={retry} />
  if (!settings) return <div className="inspector-loading">Loading agent settings…</div>

  return (
    <div className="agent-settings">
      {validation && (
        <div className="inspector-error" role="alert">
          {validation}
        </div>
      )}

      <label className="settings-field">
        <span>Model</span>
        <select
          data-testid="agent-model-select"
          value={settings.model ?? ''}
          onChange={(event) => saveField(modelPatch(event.target.value || null))}
        >
          <option value="">Not set</option>
          {models.map((model) => (
            <option key={model.label} value={model.label}>
              {model.label}
            </option>
          ))}
        </select>
      </label>

      <div className="agent-settings-budgets">
        {BUDGET_FIELDS.map((field) => (
          <label className="settings-field" key={field.key}>
            <span>{field.label}</span>
            <input
              type="number"
              min={1}
              defaultValue={settings.budgets[field.key] ?? ''}
              // Blank means null means "use the app default", and the
              // placeholder shows what that default actually is — a blank box
              // with no number is a setting the user cannot reason about.
              placeholder={defaults ? String(defaults[field.key] ?? 'no limit') : 'app default'}
              onBlur={(event) => commitBudget(field.key, event.target.value)}
            />
          </label>
        ))}
      </div>

      <OutputsEditor projectId={projectId} agentId={agent.id} slug={slug} outputs={liveOutputs} />

      <div className="agent-settings-run">
        <button
          type="button"
          className="primary"
          data-testid="run-button"
          onClick={() => act(api.startRun(projectId, slug))}
          disabled={!settings.model || live !== undefined}
        >
          Run
        </button>
        {!settings.model && (
          <p className="settings-problem">
            This agent has no model, so it cannot run. Pick one above, or{' '}
            <button type="button" className="link" onClick={() => onOpenSettings('models')}>
              add a model in Settings
            </button>
            .
          </p>
        )}
        {live && <p className="settings-hint">A run is in progress: {stageSummary(live)}</p>}
      </div>

      <h3 className="agent-settings-heading">Runs</h3>
      <ul className="run-list">
        {mine.length === 0 && <li className="settings-empty">No runs yet.</li>}
        {mine.map((run) => (
          <li key={run.run_id} className={`run-item run-item-${run.status}`}>
            <div className="run-item-head">
              <code>{run.run_id}</code>
              {run.kind === 'script' && <span className="run-kind-badge">script</span>}
              <span className={`run-status run-status-${run.status}`}>{run.status}</span>
              <span className="run-spend">{spendLabel(run.usage, run.usage_known)}</span>
            </div>
            {run.script ? (
              <ScriptDetail script={run.script} />
            ) : (
              <div className="run-item-detail">
                {stageSummary(run)} · {run.model.label}
              </div>
            )}
            {run.reason && <div className="run-reason">{run.reason}</div>}
            {!run.script && <StageTimeline run={run} />}
            <RunLinks projectId={projectId} run={run} />
            <div className="run-item-actions">
              {(run.status === 'running' || run.status === 'pending') && (
                <button type="button" onClick={() => act(api.cancelRun(projectId, slug, run.run_id))}>
                  Cancel
                </button>
              )}
              {/* A script run has no stage to resume from: run it again. */}
              {run.kind === 'agent' &&
                (run.status === 'failed' || run.status === 'cancelled' || run.status === 'interrupted') && (
                // SPEC §5: a re-run resumes from the failed stage; earlier
                // stages' outputs are files that already exist.
                <button type="button" onClick={() => act(api.resumeRun(projectId, slug, run.run_id))}>
                  Resume
                </button>
              )}
              <button type="button" onClick={() => removeRun(run.run_id)}>
                Delete
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

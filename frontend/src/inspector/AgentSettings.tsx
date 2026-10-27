import { useCallback, useMemo, useState, type KeyboardEvent } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { AgentSettingsView } from '../api/runTypes'
import type { NodeView } from '../api/types'
import { outputsOf, templateFromOutputNodes } from '../canvas/outputs'
import { RunLinks } from '../runs/RunLinks'
import { canResume, deleteRun, runCall } from '../runs/runActions'
import { stageRunBadge, stageRunSource } from '../runs/runStatus'
import { ScriptDetail } from '../runs/ScriptDetail'
import type { SectionId } from '../settings/SettingsSheet'
import { StageTimeline } from '../runs/StageTimelineView'
import { LoadFailed } from '../shell/LoadFailed'
import { useLoad } from '../shell/useLoad'
import { useAppStore } from '../store/appStore'
import { useCanvasStore } from '../store/canvasStore'
import { isWorkflowRun, runsForAgent, stageSummary, useRunStore } from '../store/runStore'
import { useToastStore } from '../store/toastStore'
import { COPILOT_MODEL_MAX_CHARS } from '../settings/sharedSettings'
import { modelPatch, parseTimeLimit, timeLimitPatch, TIME_LIMIT_MAX_MINUTES } from './agentSettingsForm'
import { OutputsEditor } from './OutputsEditor'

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
  const defaults = useAppStore((s) => s.settings?.defaults ?? null)
  const pushToast = useToastStore((s) => s.push)
  // Inline form validation only (D13a) — a time limit out of range never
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

  // The text of the two fields. Each one follows its saved value when that
  // changes (a save, a refused save, an edit in VS Code or by the Assistant
  // when the pane loads again) — adjusted during render, React's pattern
  // for state that follows a prop — and keeps what the user types otherwise.
  const [modelSeen, setModelSeen] = useState<string | null | undefined>(undefined)
  const [modelText, setModelText] = useState('')
  if (settings && settings.model !== modelSeen) {
    setModelSeen(settings.model)
    setModelText(settings.model ?? '')
  }
  const [limitSeen, setLimitSeen] = useState<number | null | undefined>(undefined)
  const [limitText, setLimitText] = useState('')
  if (settings && settings.time_limit_minutes !== limitSeen) {
    setLimitSeen(settings.time_limit_minutes)
    setLimitText(settings.time_limit_minutes === null ? '' : String(settings.time_limit_minutes))
  }

  // Each kind: this list is where a run is deleted (SPEC §7), a script run
  // and a stage run too.
  const mine = useMemo(() => runsForAgent(runs, agent.path, { kind: 'any' }), [runs, agent.path])
  // The current output template, read off the canvas view's own derived
  // Output rows (D2) rather than this pane's one-time settings fetch —
  // TASK-056b: kept in step by every `canvas.changed` frame (the Assistant,
  // a hand edit, or this editor's own save), so `OutputsEditor` always has a
  // live baseline to reseed from or flag a conflict against, never a copy
  // that can only go stale until this whole pane remounts.
  const liveOutputs = useMemo(() => templateFromOutputNodes(outputsOf(nodes, agent.id)), [nodes, agent.id])
  // Workflow runs only (agent and stage runs): the server allows one live
  // workflow run per agent, and a live script run does not block one.
  const live = mine.find((run) => isWorkflowRun(run) && (run.status === 'running' || run.status === 'pending'))

  // A narrow PATCH only (D2's partial-merge design): `patch` carries exactly
  // the field(s) this one edit changed — `modelPatch`/`timeLimitPatch` below
  // build it — never the whole `AgentSettingsView`, and in particular never
  // `outputs`, which `OutputsEditor` owns entirely on its own. Sending the
  // whole object here would silently overwrite an output-template (or
  // model or time limit) change made elsewhere — the Assistant, VS Code, the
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

  // A field saves when it loses the focus (or on Enter), and only when its
  // value changed: a Tab through the pane writes nothing.
  const commitModel = (raw: string) => {
    if (!settings) return
    const model = raw.trim() === '' ? null : raw.trim()
    if (model !== settings.model) saveField(modelPatch(model))
  }

  // A number field gives '' for text that it cannot hold ("1e"), with
  // `validity.badInput` set: that is not a blank field (`railInput` in the
  // Settings sheet reads it the same way).
  const commitTimeLimit = (field: Pick<HTMLInputElement, 'value' | 'validity'>) => {
    if (!settings) return
    const minutes = field.validity.badInput ? 'invalid' : parseTimeLimit(field.value)
    if (minutes === 'invalid') {
      setValidation(
        `The time limit must be a whole number of minutes from 1 to ${TIME_LIMIT_MAX_MINUTES}. Leave it blank to use the app default.`,
      )
      return
    }
    setValidation(null)
    if (minutes !== settings.time_limit_minutes) saveField(timeLimitPatch(minutes))
  }

  const blurOnEnter = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') event.currentTarget.blur()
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
        <span>Copilot model</span>
        <input
          type="text"
          data-testid="agent-model"
          spellCheck={false}
          maxLength={COPILOT_MODEL_MAX_CHARS}
          value={modelText}
          onChange={(event) => setModelText(event.target.value)}
          // Blank means null means "use the app default", and the
          // placeholder shows what that default actually is — a blank box
          // with no value is a setting the user cannot reason about.
          placeholder={defaults?.agent_model ?? 'Copilot default'}
          onBlur={(event) => commitModel(event.target.value)}
          onKeyDown={blurOnEnter}
        />
      </label>

      <label className="settings-field">
        <span>Time limit (minutes)</span>
        <input
          type="number"
          min={1}
          max={TIME_LIMIT_MAX_MINUTES}
          step={1}
          value={limitText}
          onChange={(event) => setLimitText(event.target.value)}
          placeholder={defaults ? String(defaults.stage_time_limit_minutes) : 'app default'}
          onBlur={(event) => commitTimeLimit(event.target)}
          onKeyDown={blurOnEnter}
        />
      </label>
      <p className="settings-hint">
        A blank field uses the app default.{' '}
        <button type="button" className="link" onClick={() => onOpenSettings('copilot')}>
          Change the defaults in Settings
        </button>
      </p>

      <OutputsEditor projectId={projectId} slug={slug} outputs={liveOutputs} />

      <div className="agent-settings-run">
        <button
          type="button"
          className="primary"
          data-testid="run-button"
          onClick={() => runCall(api.startRun(projectId, slug))}
          disabled={live !== undefined}
        >
          Run
        </button>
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
              {run.stage_run && <span className="run-kind-badge">{stageRunBadge(run.stage_run)}</span>}
              <span className={`run-status run-status-${run.status}`}>{run.status}</span>
            </div>
            {run.script ? (
              <ScriptDetail script={run.script} />
            ) : (
              <div className="run-item-detail">
                {stageSummary(run)} · {run.model ?? 'Copilot default model'}
                {run.stage_run && ` · ${stageRunSource(run.stage_run)}`}
              </div>
            )}
            {run.reason && <div className="run-reason">{run.reason}</div>}
            {!run.script && <StageTimeline run={run} />}
            <RunLinks projectId={projectId} run={run} />
            <div className="run-item-actions">
              {(run.status === 'running' || run.status === 'pending') && (
                <button type="button" onClick={() => runCall(api.cancelRun(projectId, slug, run.run_id))}>
                  Cancel
                </button>
              )}
              {/* A script run has no stage to resume from: run it again. */}
              {canResume(run) && (
                // SPEC §5: a re-run resumes from the failed stage; earlier
                // stages' outputs are files that already exist.
                <button type="button" onClick={() => runCall(api.resumeRun(projectId, slug, run.run_id))}>
                  Resume
                </button>
              )}
              <button type="button" onClick={() => deleteRun(projectId, run)}>
                Delete
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

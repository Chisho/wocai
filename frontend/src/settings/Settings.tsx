import { useCallback, useEffect, useState } from 'react'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { AppSettings, ModelPayload, ModelView } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { useUserStore } from '../store/userStore'
// Explicit extension, unlike every other import in this codebase: this
// folder holds both `ModelForm.tsx` (the component) and `modelForm.ts` (the
// pure logic), whose names differ only in casing. Extensionless resolution
// tries `.ts` before `.tsx`, so on a case-insensitive filesystem — Windows,
// macOS — `./ModelForm` silently resolves to the logic module. The extension
// removes the ambiguity; `allowImportingTsExtensions` is already on.
import { ModelForm } from './ModelForm.tsx'
import { TRIGGER_MAX, maskingDraftFrom, maskingProblem, toMasking, type MaskingDraft } from './masking'
import { AppMemoryEditor } from '../assistant/MemoryDrawer'

const NEW_MODEL = '\u0000new'

// The two loop rails are optional: a blank field is null, "no limit"
// (the app default). The script and history caps always hold a number.
// Masking is a block of its own, below.
type RailKey =
  | 'stage_token_budget'
  | 'max_iterations'
  | 'script_timeout_s'
  | 'script_memory_cap_mb'
  | 'script_output_cap_bytes'
const DEFAULT_FIELDS: { key: RailKey; label: string; hint: string; optional?: boolean }[] = [
  {
    key: 'stage_token_budget',
    label: 'Stage token budget',
    hint: 'Prompt + completion tokens one stage may spend before the run stops. Blank: no limit.',
    optional: true,
  },
  {
    key: 'max_iterations',
    label: 'Max loop iterations',
    hint: 'How many model calls one stage may make before the run stops. Blank: no limit.',
    optional: true,
  },
  { key: 'script_timeout_s', label: 'Script timeout (s)', hint: 'Per script run.' },
  { key: 'script_memory_cap_mb', label: 'Script memory cap (MB)', hint: 'Per script run.' },
  {
    key: 'script_output_cap_bytes',
    label: 'Script output cap (bytes)',
    hint: 'How much stdout/stderr comes back to the loop.',
  },
]

// The history caps always hold a number; only the two loop rails above may be null.
type HistoryKey = 'history_max_entries' | 'history_max_bytes' | 'history_blob_cap_bytes' | 'history_mirror_cap_bytes'
const HISTORY_FIELDS: { key: HistoryKey; label: string; format: (value: number) => string }[] = [
  { key: 'history_max_entries', label: 'Max entries', format: (value) => String(value) },
  {
    key: 'history_max_bytes',
    label: 'Max blob bytes',
    format: (value) => `${(value / (1024 * 1024)).toFixed(0)} MB`,
  },
  {
    key: 'history_blob_cap_bytes',
    label: 'Per-file capture cap',
    format: (value) => `${(value / (1024 * 1024)).toFixed(0)} MB`,
  },
  {
    key: 'history_mirror_cap_bytes',
    label: 'Per-file watcher cap',
    format: (value) => `${(value / (1024 * 1024)).toFixed(0)} MB`,
  },
]

/** A delete the server refused with 409 `model_in_use`, awaiting a replacement. */
interface InUse {
  label: string
  /** The server's sentence: why the delete was refused. */
  message: string
  /** The server's list: which agents still reference it. May be empty. */
  detail: string
  replacement: string
}

export function Settings({ onClose }: { onClose: () => void }) {
  const assistantModel = useUserStore((s) => s.settings?.assistant_model ?? null)
  const patchUser = useUserStore((s) => s.patch)
  const [models, setModels] = useState<ModelView[]>([])
  const [app, setApp] = useState<AppSettings | null>(null)
  const [appDraft, setAppDraft] = useState<AppSettings | null>(null)
  // The Masking block is edited as strings (see `masking.ts`), so an
  // out-of-range or half-typed value is named instead of saved.
  const [maskingDraft, setMaskingDraft] = useState<MaskingDraft | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const [tests, setTests] = useState<Record<string, string>>({})
  const [inUse, setInUse] = useState<InUse | null>(null)
  const pushToast = useToastStore((s) => s.push)

  const loadModels = useCallback(
    () => api.listModels().then((result) => setModels(result.models)),
    [],
  )

  useEffect(() => {
    // The app section is loaded once and edited as a draft, so a model
    // mutation (which reloads only the model list) never discards a host path
    // the user is halfway through typing.
    Promise.all([loadModels(), api.getAppSettings()])
      .then(([, settings]) => {
        setApp(settings)
        setAppDraft(settings)
        setMaskingDraft(maskingDraftFrom(settings.defaults.masking))
      })
      .catch((failure) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }, [loadModels, pushToast])

  const submitModel = async (payload: ModelPayload) => {
    try {
      if (editing === NEW_MODEL) await api.createModel(payload)
      else if (editing) await api.updateModel(editing, payload)
      setEditing(null)
      await loadModels()
      await useAppStore.getState().reloadModels()
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  const test = async (label: string) => {
    setTests((current) => ({ ...current, [label]: 'testing…' }))
    try {
      const result = await api.testModel(label)
      setTests((current) => ({
        ...current,
        [label]: `ok — ${result.latency_ms} ms · ${result.model} · replied “${result.sample}”`,
      }))
    } catch (failure) {
      // The server's message verbatim. An auth failure or a wrong base URL is
      // the entire reason this button exists; paraphrasing it hides the cause
      // the user needs to act on (SPEC §12).
      setTests((current) => ({ ...current, [label]: errorMessage(failure) }))
    }
  }

  const remove = async (label: string, replacement?: string) => {
    try {
      await api.deleteModel(label, replacement)
      setInUse(null)
      await loadModels()
      await useAppStore.getState().reloadModels()
    } catch (failure) {
      if (failure instanceof ApiError && failure.code === 'model_in_use') {
        // SPEC §8: "deleting a model in use prompts for a replacement". The
        // server already named the agents in `detail` — show that list rather
        // than a generic refusal, then retry the same DELETE with
        // ?replacement=<label>.
        // Both halves. The server puts the explanation in `message` and the
        // bare list of users in `detail`; showing only the list leaves the
        // panel stating names with no sentence saying what is wrong.
        setInUse({
          label,
          message: failure.message,
          detail: failure.detail ?? '',
          replacement: '',
        })
        return
      }
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  const maskingError = maskingDraft ? maskingProblem(maskingDraft) : null
  // The PUT replaces the whole document, as for the other rails: send the
  // draft, with the Masking block as numbers again when it is valid.
  const appToSave =
    appDraft && maskingDraft && maskingError === null
      ? { ...appDraft, defaults: { ...appDraft.defaults, masking: toMasking(maskingDraft) } }
      : appDraft

  const saveApp = async () => {
    if (!appToSave || maskingError) return
    try {
      const saved = await api.saveAppSettings(appToSave)
      // Both copies come from the response, not from the draft: the server is
      // authoritative, and it may normalize what it was sent.
      setApp(saved)
      setAppDraft(saved)
      setMaskingDraft(maskingDraftFrom(saved.defaults.masking))
      useAppStore.getState().setSettings(saved)
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  // A masking draft with a problem is unsaved work too, even though it has
  // no valid document to compare yet.
  const appDirty =
    app !== null &&
    appToSave !== null &&
    (maskingError !== null || JSON.stringify(app) !== JSON.stringify(appToSave))

  return (
    <div className="settings">
      <header className="settings-header">
        <button type="button" onClick={onClose}>
          ← Back
        </button>
        <h1>Settings</h1>
      </header>

      <section className="settings-section">
        <h2>Models</h2>
        <p className="settings-hint">
          Keys live in the app's config folder, never inside a project, and are never sent back to
          this screen (SPEC §8). A project folder you zip and carry between machines contains no
          secret.
        </p>

        <ul className="settings-list">
          {models.length === 0 && <li className="settings-empty">No models configured yet.</li>}
          {models.map((model) => (
            <li key={model.label} className="model-row">
              <div className="model-row-main">
                <span className="model-row-label">{model.label}</span>
                <code className="model-row-detail">
                  {model.model} · {model.base_url}
                </code>
                <span className="model-row-key">
                  {model.key_file
                    ? `key file: ${model.key_file}`
                    : model.key_set
                      ? 'key stored'
                      : 'no key'}
                </span>
              </div>
              <div className="model-row-actions">
                <button type="button" onClick={() => void test(model.label)}>
                  Test connection
                </button>
                <button type="button" onClick={() => setEditing(model.label)}>
                  Edit
                </button>
                <button type="button" onClick={() => void remove(model.label)}>
                  Delete
                </button>
              </div>
              {tests[model.label] && (
                <div className="test-result" aria-live="polite">
                  {tests[model.label]}
                </div>
              )}
              {editing === model.label && (
                <ModelForm
                  mode="edit"
                  initial={model}
                  onSubmit={submitModel}
                  onCancel={() => setEditing(null)}
                />
              )}
              {inUse?.label === model.label && (
                <div className="settings-inuse" role="alert">
                  <p>{inUse.message}</p>
                  {inUse.detail && <p className="settings-inuse-who">Still used by: {inUse.detail}</p>}
                  <label className="settings-field">
                    <span>Give those agents this model instead</span>
                    <select
                      value={inUse.replacement}
                      onChange={(event) => setInUse({ ...inUse, replacement: event.target.value })}
                    >
                      <option value="">Choose a replacement…</option>
                      {models
                        .filter((candidate) => candidate.label !== inUse.label)
                        .map((candidate) => (
                          <option key={candidate.label} value={candidate.label}>
                            {candidate.label}
                          </option>
                        ))}
                    </select>
                  </label>
                  <div className="model-form-actions">
                    <button
                      type="button"
                      disabled={!inUse.replacement}
                      onClick={() => void remove(inUse.label, inUse.replacement)}
                    >
                      Reassign and delete
                    </button>
                    <button type="button" onClick={() => setInUse(null)}>
                      Keep the model
                    </button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>

        {editing === NEW_MODEL ? (
          <ModelForm
            mode="create"
            initial={null}
            onSubmit={submitModel}
            onCancel={() => setEditing(null)}
          />
        ) : (
          <button type="button" onClick={() => setEditing(NEW_MODEL)}>
            Add a model
          </button>
        )}
      </section>

      {appDraft && (
        <section className="settings-section">
          <h2>Application</h2>

          <label className="settings-field">
            <span>Assistant model</span>
            <select
              value={assistantModel ?? ''}
              onChange={(event) => void patchUser({ assistant_model: event.target.value || null })}
            >
              <option value="">Not set</option>
              {models.map((model) => (
                <option key={model.label} value={model.label}>
                  {model.label}
                </option>
              ))}
            </select>
          </label>
          {assistantModel === null && (
            <p className="settings-hint">
              Choosing the Assistant's model is the one required setup step (SPEC §14).
            </p>
          )}

          <h3>Defaults</h3>
          {DEFAULT_FIELDS.map((field) => (
            <label className="settings-field" key={field.key}>
              <span>{field.label}</span>
              <input
                type="number"
                min={1}
                value={appDraft.defaults[field.key] ?? ''}
                placeholder={field.optional ? 'no limit' : undefined}
                onChange={(event) =>
                  setAppDraft({
                    ...appDraft,
                    defaults: {
                      ...appDraft.defaults,
                      [field.key]:
                        field.optional && event.target.value.trim() === '' ? null : Number(event.target.value),
                    },
                  })
                }
              />
              <small className="settings-hint">{field.hint}</small>
            </label>
          ))}

          {maskingDraft && (
            <fieldset className="settings-masking">
              <legend>Masking</legend>
              <p className="settings-hint">
                In a long stage or Assistant turn, old tool results fill the context. Masking
                replaces the old ones with a short note in the request to the model. The stored
                messages do not change.
              </p>
              <label className="settings-radio">
                <input
                  type="checkbox"
                  checked={maskingDraft.enabled}
                  onChange={(event) => setMaskingDraft({ ...maskingDraft, enabled: event.target.checked })}
                />
                <span>Clear old tool results</span>
              </label>
              <label className="settings-field">
                <span>Clear when the context is this full</span>
                <input
                  type="number"
                  step="any"
                  min={0}
                  max={TRIGGER_MAX}
                  value={maskingDraft.triggerRatio}
                  onChange={(event) => setMaskingDraft({ ...maskingDraft, triggerRatio: event.target.value })}
                />
                <small className="settings-hint">
                  A share of the model's context window, above 0 and at most {TRIGGER_MAX}. A model
                  with no context window set clears at 100,000 tokens.
                </small>
              </label>
              <label className="settings-field">
                <span>Keep the last N results</span>
                <input
                  type="number"
                  min={1}
                  step={1}
                  value={maskingDraft.keepRecent}
                  onChange={(event) => setMaskingDraft({ ...maskingDraft, keepRecent: event.target.value })}
                />
                <small className="settings-hint">The newest tool results always stay in full.</small>
              </label>
              <label className="settings-field">
                <span>Clear only when at least this many tokens can go</span>
                <input
                  type="number"
                  min={0}
                  step={1}
                  value={maskingDraft.minClearTokens}
                  onChange={(event) => setMaskingDraft({ ...maskingDraft, minClearTokens: event.target.value })}
                />
                <small className="settings-hint">
                  Each clearing changes the start of the context, so the provider's cache must fill
                  again. A small clearing can cost more than it saves.
                </small>
              </label>
              {maskingError && <p className="settings-problem">{maskingError}</p>}
            </fieldset>
          )}

          <div className="model-form-actions">
            <button
              type="button"
              className="primary"
              onClick={() => void saveApp()}
              disabled={!appDirty || maskingError !== null}
            >
              Save application settings
            </button>
            {appDirty && <span className="dirty" title="Unsaved changes">●</span>}
          </div>

          <h3>History</h3>
          <ul className="settings-list">
            {HISTORY_FIELDS.map((field) => (
              <li key={field.key} className="settings-readonly-row">
                <span>{field.label}</span>
                <code>{field.format(appDraft.defaults[field.key])}</code>
              </li>
            ))}
          </ul>
          <p className="settings-hint">
            History is app-managed and capped; it is not version control. Put the project folder in
            git for durable versioning.
          </p>
        </section>
      )}

      <section className="settings-section">
        <h2>Assistant memory (app-wide)</h2>
        <p className="settings-hint">
          Facts the Assistant keeps across every project: preferences, corrections, what worked.
          Plain Markdown, one dated bullet per fact; edit it freely. A text holding a configured
          API key is refused. Each project's own memory is in its Assistant panel, under Memory.
        </p>
        <AppMemoryEditor />
      </section>
    </div>
  )
}

import { useId, useState, type FormEvent } from 'react'

import type { ModelPayload, ModelView } from '../api/runTypes'
import {
  EMPTY_DRAFT,
  MIN_CONTEXT_WINDOW,
  draftFromView,
  draftProblem,
  toModelPayload,
  type ModelDraft,
} from './modelForm'

export function ModelForm({
  mode,
  initial,
  onSubmit,
  onCancel,
}: {
  mode: 'create' | 'edit'
  initial: ModelView | null
  onSubmit: (payload: ModelPayload) => Promise<void>
  onCancel: () => void
}) {
  const [draft, setDraft] = useState<ModelDraft>(initial ? draftFromView(initial) : EMPTY_DRAFT)
  const [busy, setBusy] = useState(false)
  const hintId = useId()
  const set = (patch: Partial<ModelDraft>) => setDraft({ ...draft, ...patch })
  const problem = draftProblem(draft, mode)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (problem) return
    setBusy(true)
    try {
      await onSubmit(toModelPayload(draft, mode))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="model-form" onSubmit={submit}>
      <label className="settings-field">
        <span>Label</span>
        <input
          value={draft.label}
          onChange={(event) => set({ label: event.target.value })}
          // Agents reference a model by its label (SPEC §8). Renaming one
          // would strand every agent.json pointing at the old name, so v1
          // edits everything except the label; to rename, add and reassign.
          readOnly={mode === 'edit'}
          autoFocus={mode === 'create'}
        />
      </label>

      <label className="settings-field">
        <span>Base URL</span>
        <input
          value={draft.base_url}
          onChange={(event) => set({ base_url: event.target.value })}
          placeholder="https://api.z.ai/api/paas/v4"
        />
      </label>

      <label className="settings-field">
        <span>Model name</span>
        <input
          value={draft.model}
          onChange={(event) => set({ model: event.target.value })}
          placeholder="GLM-5.3-Flash"
        />
      </label>

      <fieldset className="settings-keys">
        <legend>API key</legend>
        <label className="settings-radio">
          <input
            type="radio"
            name={`key-source-${mode}-${initial?.label ?? 'new'}`}
            checked={draft.keySource === 'inline'}
            onChange={() => set({ keySource: 'inline' })}
          />
          <span>Paste a key</span>
        </label>
        <label className="settings-radio">
          <input
            type="radio"
            name={`key-source-${mode}-${initial?.label ?? 'new'}`}
            checked={draft.keySource === 'file'}
            onChange={() => set({ keySource: 'file' })}
          />
          <span>Read it from a file in the config folder</span>
        </label>

        {draft.keySource === 'inline' ? (
          <label className="settings-field">
            <span>Key</span>
            <input
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={draft.key}
              onChange={(event) => set({ key: event.target.value })}
              placeholder={
                mode === 'edit'
                  ? 'Leave blank to keep the stored key'
                  : 'Paste the API key — it is stored in the config folder, never in a project'
              }
            />
          </label>
        ) : (
          <label className="settings-field">
            <span>Key file</span>
            <input
              value={draft.keyFile}
              onChange={(event) => set({ keyFile: event.target.value })}
              placeholder="zai.key"
            />
          </label>
        )}

        <p className="settings-hint">
          {/* Said out loud, because a blank password field is otherwise
              ambiguous and a user who assumes "blank = no key" will retype a
              secret they did not need to handle. */}
          The key is write-only: the server stores it and never sends it back,
          not even a masked hint. This field is empty every time you open it.
          {mode === 'edit' ? ' Leave it blank and the stored key is untouched.' : ''}
        </p>
      </fieldset>

      <div className="model-form-row">
        <label className="settings-field">
          <span>Temperature</span>
          <input
            value={draft.temperature}
            onChange={(event) => set({ temperature: event.target.value })}
            placeholder="server default"
          />
        </label>
        <label className="settings-field">
          <span>Max tokens</span>
          <input
            value={draft.maxTokens}
            onChange={(event) => set({ maxTokens: event.target.value })}
            placeholder="server default"
          />
        </label>
      </div>

      <label className="settings-field">
        <span>Context window (tokens)</span>
        {/* A text field, as Max tokens: a number field gives '' for "32k",
            and an edit would then clear the window without a word. */}
        <input
          value={draft.contextWindow}
          onChange={(event) => set({ contextWindow: event.target.value })}
          placeholder="none"
        />
        <small className="settings-hint">
          A whole number, at least {MIN_CONTEXT_WINDOW}, or blank. Set this for a model with a small
          window, or masking and compaction start too late.
        </small>
      </label>

      <fieldset className="settings-keys">
        <legend>Prices (optional)</legend>
        <div className="model-form-row">
          <label className="settings-field">
            <span>Input price</span>
            <input inputMode="decimal" value={draft.priceInput} onChange={(event) => set({ priceInput: event.target.value })} placeholder="none" />
          </label>
          <label className="settings-field">
            <span>Cached input price</span>
            <input inputMode="decimal" value={draft.priceCached} onChange={(event) => set({ priceCached: event.target.value })} placeholder="the input price" />
          </label>
          <label className="settings-field">
            <span>Output price</span>
            <input inputMode="decimal" value={draft.priceOutput} onChange={(event) => set({ priceOutput: event.target.value })} placeholder="none" />
          </label>
        </div>
        <p className="settings-hint">
          USD per million tokens. Wocai uses them only to show costs; a budget stays in tokens. With no
          prices, a cost shows as —.
        </p>
      </fieldset>

      <label className="settings-radio">
        <input
          type="checkbox"
          checked={draft.sendReasoning}
          aria-describedby={`${hintId}-send-reasoning`}
          onChange={(event) => set({ sendReasoning: event.target.checked })}
        />
        <span>Send the model's reasoning back</span>
      </label>
      <p id={`${hintId}-send-reasoning`} className="settings-hint">
        Turn this on if the provider asks for it, such as z.ai's GLM-5.3. Leave it off for a provider
        that refuses unknown fields.
      </p>

      <label className="settings-field">
        <span>Reasoning effort</span>
        <input
          value={draft.reasoningEffort}
          onChange={(event) => set({ reasoningEffort: event.target.value })}
          aria-describedby={`${hintId}-reasoning-effort`}
        />
        <small id={`${hintId}-reasoning-effort`} className="settings-hint">
          Optional. One word the provider knows, for example low, high or max for z.ai. If you leave this
          empty, Wocai sends nothing.
        </small>
      </label>

      {problem && <p className="settings-problem">{problem}</p>}

      <div className="model-form-actions">
        <button type="submit" disabled={problem !== null || busy}>
          {mode === 'create' ? 'Add model' : 'Save changes'}
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}

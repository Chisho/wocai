import { useEffect, useState } from 'react'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ModelPayload, ModelView, Prices } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { useUserStore } from '../store/userStore'
// Explicit extension: `ModelForm.tsx` (the component) and `modelForm.ts` (the
// pure logic) differ only in casing; extensionless resolution tries `.ts`
// first, so on a case-insensitive filesystem `./ModelForm` would resolve to
// the logic module.
import { ModelForm } from './ModelForm.tsx'
import { hostOf } from './modelForm'

const NEW_MODEL = '\u0000new'

/** A delete the server refused with 409 `model_in_use`, waiting for a replacement. */
interface InUse {
  label: string
  /** The server's sentence: why it refused the delete. */
  message: string
  /** The server's list: the agents, and the users whose Assistant model it is. */
  detail: string
  replacement: string
}

function keyState(model: ModelView): string {
  if (model.key_file) return `key file: ${model.key_file}`
  return model.key_set ? 'key stored' : 'no key'
}

function pricesLine(prices: Prices | null): string {
  if (!prices) return 'No prices: costs show as —.'
  const cached = prices.cached_input ?? prices.input
  return `USD per million tokens: input ${prices.input}, cached input ${cached}, output ${prices.output}`
}

/** Settings → Models (SPEC §8): the entries, Test connection, Edit, Delete
 *  with a replacement when the model is in use, and Add a model. */
export function ModelsSection() {
  const models = useAppStore((s) => s.models)
  const reloadModels = useAppStore((s) => s.reloadModels)
  const pushToast = useToastStore((s) => s.push)
  const [editing, setEditing] = useState<string | null>(null)
  const [tests, setTests] = useState<Record<string, string>>({})
  const [inUse, setInUse] = useState<InUse | null>(null)

  useEffect(() => {
    reloadModels().catch((failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }, [reloadModels, pushToast])

  const submitModel = async (payload: ModelPayload) => {
    try {
      if (editing === NEW_MODEL) await api.createModel(payload)
      else if (editing) await api.updateModel(editing, payload)
      setEditing(null)
      await reloadModels()
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  const test = async (label: string) => {
    setTests((current) => ({ ...current, [label]: 'Testing…' }))
    try {
      const result = await api.testModel(label)
      setTests((current) => ({
        ...current,
        [label]: result.ok
          ? `OK: ${result.latency_ms} ms · ${result.model} · replied “${result.sample}”`
          : (result.message ?? 'The test did not pass.'),
      }))
    } catch (failure) {
      // The server's message as it is: an auth failure or a wrong base URL is
      // why this button exists (SPEC §12).
      setTests((current) => ({ ...current, [label]: errorMessage(failure) }))
    }
  }

  const remove = async (label: string, replacement?: string) => {
    try {
      await api.deleteModel(label, replacement)
      setInUse(null)
      await reloadModels()
      // A replacement may have changed this user's Assistant model too.
      if (replacement) await useUserStore.getState().load()
    } catch (failure) {
      if (failure instanceof ApiError && failure.code === 'model_in_use') {
        setInUse({ label, message: failure.message, detail: failure.detail ?? '', replacement: '' })
        return
      }
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  return (
    <>
      <p className="form-note">
        Wocai keeps the keys in its config folder, never in a project, and never sends a key to this screen.
        A project folder that you copy to a different computer holds no secret.
      </p>
      {models.length === 0 ? (
        <p className="settings-empty">No model is configured.</p>
      ) : (
        <ul className="form-group model-list">
          {models.map((model) => (
            <li key={model.label} className="model-row">
              <div className="model-row-main">
                <span className="model-row-label">{model.label}</span>
                <span className="model-row-detail">
                  {model.model} · {hostOf(model.base_url)} · {keyState(model)}
                </span>
                <span className="model-row-detail">{pricesLine(model.prices)}</span>
              </div>
              <div className="model-row-actions">
                <button type="button" className="wc-btn" onClick={() => void test(model.label)}>
                  Test connection
                </button>
                <button type="button" className="wc-btn" onClick={() => setEditing(model.label)}>
                  Edit
                </button>
                <button type="button" className="wc-btn danger" onClick={() => void remove(model.label)}>
                  Delete
                </button>
              </div>
              {tests[model.label] && (
                <div className="test-result" aria-live="polite">
                  {tests[model.label]}
                </div>
              )}
              {editing === model.label && (
                <ModelForm mode="edit" initial={model} onSubmit={submitModel} onCancel={() => setEditing(null)} />
              )}
              {inUse?.label === model.label && (
                <div className="settings-inuse" role="alert">
                  <p>{inUse.message}</p>
                  {inUse.detail && <p className="settings-inuse-who">Used by: {inUse.detail}</p>}
                  <label className="settings-field">
                    <span>Use this model instead</span>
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
                      className="wc-btn danger"
                      disabled={!inUse.replacement}
                      onClick={() => void remove(inUse.label, inUse.replacement)}
                    >
                      Replace and delete
                    </button>
                    <button type="button" className="wc-btn" onClick={() => setInUse(null)}>
                      Keep the model
                    </button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {editing === NEW_MODEL ? (
        <div className="form-group model-new">
          <ModelForm mode="create" initial={null} onSubmit={submitModel} onCancel={() => setEditing(null)} />
        </div>
      ) : (
        <div className="form-actions">
          <button type="button" className="wc-btn primary lg" onClick={() => setEditing(NEW_MODEL)}>
            Add a model
          </button>
        </div>
      )}
    </>
  )
}

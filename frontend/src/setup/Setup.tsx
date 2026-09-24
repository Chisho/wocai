import { useState } from 'react'

import { api } from '../api/client'
import type { ModelPayload } from '../api/runTypes'
import { ModelForm } from '../settings/ModelForm.tsx'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { setupStep } from './setup'

function errorMessage(failure: unknown): string {
  return failure instanceof Error ? failure.message : 'Something went wrong'
}

/**
 * SPEC §14: add one model, test the connection, choose the Assistant's
 * model, optionally set the host projects path, then land on an empty
 * canvas with the Assistant greeting. The app has a project picker the spec
 * does not mention, so the last step creates the first project (CR-005
 * delta 3). "Setup done" is derived from two GETs the app store already
 * holds; nothing is written except through the existing routes.
 */
export function Setup({ onOpen, onSkip }: { onOpen: (projectId: string) => void; onSkip: () => void }) {
  const settings = useAppStore((s) => s.settings)
  const models = useAppStore((s) => s.models)
  const setSettings = useAppStore((s) => s.setSettings)
  const reloadModels = useAppStore((s) => s.reloadModels)
  const step = setupStep(models, settings)
  const pushToast = useToastStore((s) => s.push)
  const [test, setTest] = useState<string | null>(null)
  const [assistant, setAssistant] = useState<string>(models[0]?.label ?? '')
  const [hostPath, setHostPath] = useState<string>(settings?.host_projects_path ?? '')
  const [projectName, setProjectName] = useState('first-project')

  const addModel = async (payload: ModelPayload) => {
    try {
      await api.createModel(payload)
      await reloadModels()
      // `payload.label` is always set here — `toModelPayload` never omits it
      // — but `ModelPayload` (generated from the same request schema PATCH
      // uses) types every field optional, so the fallback is for the
      // compiler, not a real case.
      setAssistant(payload.label ?? '')
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  const testConnection = async (label: string) => {
    setTest('testing…')
    try {
      const result = await api.testModel(label)
      setTest(`ok — ${result.latency_ms} ms · ${result.model} · replied “${result.sample}”`)
    } catch (failure) {
      // A failed test does not block the next step: a user without network
      // can finish setup; the line says "not tested".
      setTest(`${errorMessage(failure)} — you can continue and test again in Settings.`)
    }
  }

  const saveAssistant = async () => {
    if (!settings || !assistant) return
    try {
      const saved = await api.saveAppSettings({
        ...settings,
        assistant_model: assistant,
        host_projects_path: hostPath.trim() || null,
      })
      setSettings(saved)
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  const createProject = async () => {
    try {
      const { id } = await api.createProject(projectName)
      onOpen(id)
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  return (
    <div className="setup">
      <h1>Welcome to Wocai</h1>
      <p className="settings-hint">Three steps, then an empty canvas and the Assistant.</p>

      <section className={`setup-step${step === 'model' ? ' setup-step-active' : ''}`}>
        <h2>1. Add a model</h2>
        {models.length === 0 ? (
          // Before any model exists, this form's own Cancel button is the
          // only way to leave step 1, so it doubles as skip. ModelForm's
          // button still reads "Cancel" (its label is not a prop) — the
          // "Skip setup for now" link below does the naming instead.
          <ModelForm mode="create" initial={null} onSubmit={addModel} onCancel={onSkip} />
        ) : (
          <ul className="settings-list">
            {models.map((model) => (
              <li key={model.label} className="model-row">
                <span className="model-row-label">{model.label}</span>
                <code className="model-row-detail">{model.model}</code>
                <button type="button" onClick={() => void testConnection(model.label)}>
                  Test connection
                </button>
              </li>
            ))}
          </ul>
        )}
        {test && (
          <div className="test-result" aria-live="polite">
            {test}
          </div>
        )}
      </section>

      <section className={`setup-step${step === 'assistant' ? ' setup-step-active' : ''}`}>
        <h2>2. Choose the Assistant’s model</h2>
        <label className="settings-field">
          <span>Assistant model</span>
          <select value={assistant} onChange={(event) => setAssistant(event.target.value)} disabled={models.length === 0}>
            <option value="">Choose…</option>
            {models.map((model) => (
              <option key={model.label} value={model.label}>
                {model.label}
              </option>
            ))}
          </select>
        </label>
        <label className="settings-field">
          <span>Host projects path (optional)</span>
          <input
            value={hostPath}
            onChange={(event) => setHostPath(event.target.value)}
            placeholder="D:\Wocai\projects  or  /home/you/wocai/projects"
            disabled={models.length === 0}
          />
        </label>
        <p className="settings-hint">
          Where the projects folder lives on this machine, in the host’s own form. It enables the
          “Open in VS Code” buttons; leave it empty to set it later in Settings.
        </p>
        <button type="button" className="primary" onClick={() => void saveAssistant()} disabled={!assistant || step === 'project'}>
          {step === 'project' ? 'Saved' : 'Save'}
        </button>
      </section>

      <section className={`setup-step${step === 'project' ? ' setup-step-active' : ''}`}>
        <h2>3. Create your first project</h2>
        <label className="settings-field">
          <span>Project name</span>
          <input value={projectName} onChange={(event) => setProjectName(event.target.value)} disabled={step !== 'project'} />
        </label>
        <button type="button" className="primary" data-testid="project-create" onClick={() => void createProject()} disabled={step !== 'project' || !projectName.trim()}>
          Create and open
        </button>
        <button type="button" className="link" onClick={onSkip}>
          Open an existing project instead
        </button>
      </section>

      <button type="button" className="link setup-skip" onClick={onSkip}>
        Skip setup for now
      </button>
    </div>
  )
}

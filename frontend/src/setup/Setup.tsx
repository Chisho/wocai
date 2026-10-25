import { useState, type ReactNode } from 'react'
import { Check } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ModelPayload } from '../api/runTypes'
import { ModelForm } from '../settings/ModelForm.tsx'
import { SettingsLoadNote } from '../settings/SettingsLoadNote'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { useUserSettingsReady, useUserStore } from '../store/userStore'
import { setupStep, type SetupStep } from './setup'

const ORDER: readonly SetupStep[] = ['model', 'assistant', 'project']

type StepState = 'done' | 'current' | 'later'

/** One numbered step (FirstRunSetup.md): a done step shows a check and a
 *  one-line summary, the current step its controls, a later step its title. */
function Step({
  number,
  title,
  state,
  summary,
  children,
}: {
  number: number
  title: string
  state: StepState
  summary: ReactNode
  children: ReactNode
}) {
  return (
    <li className={`setup-step setup-step-${state}`} aria-current={state === 'current' ? 'step' : undefined}>
      <span className="setup-step-num" aria-hidden="true">
        {state === 'done' ? <Check /> : number}
      </span>
      <h2 className="setup-step-title">
        {title}
        {state === 'done' && <span className="visually-hidden"> (done)</span>}
      </h2>
      {state !== 'later' && <div className="setup-step-body">{state === 'done' ? summary : children}</div>}
    </li>
  )
}

/**
 * SPEC §14: add one model, test the connection, choose the Assistant's
 * model (the user's own setting, R2), then create the first project and land
 * on its empty canvas with the Assistant greeting. Three numbered steps on
 * one screen.
 */
export function Setup({ onOpen, onSkip }: { onOpen: (projectId: string) => void; onSkip: () => void }) {
  const models = useAppStore((s) => s.models)
  const reloadModels = useAppStore((s) => s.reloadModels)
  const assistantModel = useUserStore((s) => s.settings?.assistant_model ?? null)
  const patchUser = useUserStore((s) => s.patch)
  const { ready: userReady } = useUserSettingsReady()
  const pushToast = useToastStore((s) => s.push)
  const step = setupStep(models, assistantModel)
  const [test, setTest] = useState<string | null>(null)
  const [assistant, setAssistant] = useState<string>(models[0]?.label ?? '')
  const [projectName, setProjectName] = useState('first-project')

  const stateOf = (which: SetupStep): StepState => {
    const at = ORDER.indexOf(which)
    const now = ORDER.indexOf(step)
    return at < now ? 'done' : at === now ? 'current' : 'later'
  }

  const addModel = async (payload: ModelPayload) => {
    try {
      await api.createModel(payload)
      await reloadModels()
      // `toModelPayload` always sets the label; the type marks every
      // request field optional.
      setAssistant(payload.label ?? '')
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  const testConnection = async (label: string) => {
    setTest('Testing…')
    try {
      const result = await api.testModel(label)
      setTest(
        result.ok
          ? `OK: ${result.latency_ms} ms · ${result.model} · replied “${result.sample}”`
          : `${result.message ?? 'The test did not pass.'} You can continue, and test again in Settings.`,
      )
    } catch (failure) {
      // A failed test does not stop the next step: a user with no network can
      // finish setup and test again in Settings.
      setTest(`${errorMessage(failure)} You can continue, and test again in Settings.`)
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
    <main className="setup">
      <h1 className="setup-heading">Set up Wocai</h1>
      <p className="setup-lead">Three steps. Then you see an empty canvas and the Assistant.</p>
      <ol className="setup-steps">
        <Step
          number={1}
          title="Add a model"
          state={stateOf('model')}
          summary={
            <>
              <ul className="setup-models">
                {models.map((model) => (
                  <li key={model.label}>
                    <span className="setup-model-name">{model.label}</span>
                    <span className="setup-model-detail">{model.model}</span>
                    <button type="button" className="wc-btn" onClick={() => void testConnection(model.label)}>
                      Test connection
                    </button>
                  </li>
                ))}
              </ul>
              {test && (
                <p className="setup-test" aria-live="polite">
                  {test}
                </p>
              )}
            </>
          }
        >
          {/* With no model yet, the form's Cancel is the way out of step 1. */}
          <ModelForm mode="create" initial={null} onSubmit={addModel} onCancel={onSkip} />
        </Step>

        <Step
          number={2}
          title="Choose the Assistant’s model"
          state={stateOf('assistant')}
          summary={<p className="setup-summary">The Assistant uses {assistantModel}.</p>}
        >
          <label className="setup-field">
            <span>Assistant model</span>
            <select value={assistant} disabled={!userReady} onChange={(event) => setAssistant(event.target.value)}>
              <option value="">Choose a model</option>
              {models.map((model) => (
                <option key={model.label} value={model.label}>
                  {model.label}
                </option>
              ))}
            </select>
          </label>
          <SettingsLoadNote />
          <div className="setup-actions">
            <button
              type="button"
              className="wc-btn primary lg"
              disabled={!assistant || !userReady}
              onClick={() => void patchUser({ assistant_model: assistant })}
            >
              Use this model
            </button>
          </div>
        </Step>

        <Step number={3} title="Create your first project" state={stateOf('project')} summary={null}>
          <label className="setup-field">
            <span>Project name</span>
            <input value={projectName} onChange={(event) => setProjectName(event.target.value)} />
          </label>
          <div className="setup-actions">
            <button
              type="button"
              className="wc-btn primary lg"
              data-testid="project-create"
              disabled={!projectName.trim()}
              onClick={() => void createProject()}
            >
              Create and open
            </button>
            <button type="button" className="link" onClick={onSkip}>
              Open an existing project
            </button>
          </div>
        </Step>
      </ol>
      <button type="button" className="link setup-skip" onClick={onSkip}>
        Skip setup
      </button>
    </main>
  )
}

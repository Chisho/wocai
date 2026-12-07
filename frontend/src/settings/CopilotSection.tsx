import { useEffect, useRef, useState } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { CopilotCheckResult } from '../api/runTypes'
import { CopilotSignIn } from '../setup/CopilotSignIn'
import { TIME_LIMIT_FIELDS } from './rails'
import { Loading, RailFields, SaveBar, SHARED_NOTE } from './SharedSections'
import { COPILOT_MODEL_MAX_CHARS, type CopilotDraft, type SharedSettings } from './sharedSettings'

const TEXT_FIELDS: readonly { key: keyof CopilotDraft; label: string; hint: string; placeholder: string }[] = [
  {
    key: 'copilot_path',
    label: 'Path to Copilot CLI',
    hint: 'Blank: copilot on the PATH.',
    placeholder: 'copilot',
  },
  {
    key: 'agent_model',
    label: 'Model for agents',
    hint: 'The Copilot model of a stage whose agent names none, for example claude-sonnet-4.5. Blank: the default of Copilot.',
    placeholder: 'Copilot default',
  },
  {
    key: 'assistant_model',
    label: 'Model for the Assistant',
    hint: 'The Copilot model of each Assistant turn. Blank: the default of Copilot.',
    placeholder: 'Copilot default',
  },
]

type Check = { kind: 'idle' } | { kind: 'checking' } | { kind: 'done'; result: CopilotCheckResult } | { kind: 'failed'; message: string }

/**
 * Settings → Copilot (copilot-local design §9.1): the program that starts
 * Copilot CLI, the Copilot model of the agents and of the Assistant, the two
 * time limits, "Check Copilot" and the sign-in to Copilot (SPEC §8). The
 * check runs `copilot --version` on the server (`POST /copilot/check`) only
 * when the user asks: it sends no prompt, so it spends no Copilot request,
 * and it can take up to 20 s. It checks the saved settings, not the draft.
 * A sign-in that ends with `signed_in` runs the check again.
 */
export function CopilotSection({ shared }: { shared: SharedSettings }) {
  const { copilot, setCopilot } = shared
  const [check, setCheck] = useState<Check>({ kind: 'idle' })
  // The answer of a check that comes after the sheet closed changes nothing.
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  if (!copilot) return <Loading />

  const runCheck = () => {
    setCheck({ kind: 'checking' })
    api.checkCopilot().then(
      (result) => {
        if (mounted.current) setCheck({ kind: 'done', result })
      },
      (failure: unknown) => {
        if (mounted.current) setCheck({ kind: 'failed', message: errorMessage(failure) })
      },
    )
  }

  return (
    <>
      <p className="form-note">
        Wocai runs each agent stage and each Assistant turn with GitHub Copilot CLI. {SHARED_NOTE}
      </p>
      <div className="form-group">
        {TEXT_FIELDS.map((field) => (
          <label className="form-row" key={field.key}>
            <span className="form-label">
              {field.label}
              <small className="form-help">{field.hint}</small>
            </span>
            <input
              type="text"
              spellCheck={false}
              maxLength={field.key === 'copilot_path' ? undefined : COPILOT_MODEL_MAX_CHARS}
              value={copilot[field.key]}
              placeholder={field.placeholder}
              onChange={(event) => setCopilot({ ...copilot, [field.key]: event.target.value })}
            />
          </label>
        ))}
      </div>
      <RailFields shared={shared} fields={TIME_LIMIT_FIELDS} />
      <SaveBar shared={shared} />
      <h2 className="form-group-title">Check</h2>
      <div className="form-group">
        <div className="form-row">
          <span className="form-label">
            Check Copilot CLI
            <small className="form-help">
              Runs copilot --version with the saved settings and reads the stored account. It spends no Copilot
              request. It does not examine the sign-in.
            </small>
          </span>
          <button type="button" className="wc-btn" disabled={check.kind === 'checking'} onClick={runCheck}>
            {check.kind === 'checking' ? 'Checking…' : 'Check Copilot'}
          </button>
        </div>
        {check.kind === 'done' && (
          <div className="form-row copilot-check" role={check.result.found ? 'status' : 'alert'}>
            <span className="form-label">
              {check.result.found ? (
                <strong className="copilot-check-found">
                  {check.result.version ? `Found Copilot CLI ${check.result.version}` : 'Found Copilot CLI'}
                </strong>
              ) : (
                <strong className="copilot-check-missing">Copilot CLI is not ready</strong>
              )}
              <small className="form-help">{check.result.message}</small>
            </span>
          </div>
        )}
        {check.kind === 'failed' && (
          <div className="form-row copilot-check" role="alert">
            <span className="form-label">
              <strong className="copilot-check-missing">Wocai could not check Copilot CLI</strong>
              <small className="form-help">{check.message}</small>
            </span>
          </div>
        )}
      </div>
      <h2 className="form-group-title">Sign-in</h2>
      <div className="form-group">
        <div className="form-row">
          <CopilotSignIn onSignedIn={runCheck} />
        </div>
      </div>
    </>
  )
}

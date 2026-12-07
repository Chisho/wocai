import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Check } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { CopilotCheckResult } from '../api/runTypes'
import type { SectionId } from '../settings/SettingsSheet'
import { CopilotSignIn } from './CopilotSignIn'
import { useProjectsStore } from '../store/projectsStore'
import { useToastStore } from '../store/toastStore'

/** The two ways to install Copilot CLI on Windows (copilot-local design §6):
 *  the machine can have winget or npm, so the screen names both. */
const INSTALL_COMMANDS = ['winget install GitHub.Copilot', 'npm install -g @github/copilot'] as const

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

/** What the screen knows: a check runs, a check gave a result, or the
 *  request itself failed. While a check runs, the steps follow the last
 *  result (`last`), so a check after a sign-in (up to 20 s) does not send
 *  the page back to step 1. */
type Checked =
  | { kind: 'checking'; last: CopilotCheckResult }
  | { kind: 'result'; result: CopilotCheckResult }
  | { kind: 'failed'; message: string }

/** The result that the steps follow: none after a failed request. */
function resultOf(checked: Checked): CopilotCheckResult | null {
  if (checked.kind === 'checking') return checked.last
  return checked.kind === 'result' ? checked.result : null
}

/**
 * The Copilot check page (SPEC §14, copilot-local design §9.1). The app
 * opens it only when its first check, which runs in the background while
 * the projects show, did not find Copilot CLI or a stored account
 * (`initial`). Step 1 shows what is wrong, the install commands, a link to
 * Settings → Copilot (the path to Copilot CLI) and "Check again". When a
 * check finds Copilot, step 2 is the sign-in panel (SPEC §8); a sign-in
 * runs the check again. When a check finds a stored account and the user
 * has no project yet, step 3 creates the first project and opens it
 * (`onOpen`); with projects, the page closes (`onDone`). "Skip setup"
 * closes it at any time (`onDone`).
 */
export function CopilotCheck({
  initial,
  onOpen,
  onDone,
  onOpenSettings,
}: {
  initial: CopilotCheckResult
  onOpen: (projectId: string) => void
  onDone: () => void
  onOpenSettings: (section?: SectionId) => void
}) {
  const pushToast = useToastStore((s) => s.push)
  const projects = useProjectsStore((s) => s.projects)
  const [checked, setChecked] = useState<Checked>({ kind: 'result', result: initial })
  const [projectName, setProjectName] = useState('first-project')
  // The answer of a page that has gone (a skip during a check) changes nothing.
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  // Step 2 is for a first run: the list of projects says whether there is one.
  useEffect(() => {
    useProjectsStore
      .getState()
      .load()
      .catch(() => {
        // With no list, step 2 shows: a create is never wrong.
      })
  }, [])

  const shown = resultOf(checked)
  const found = shown?.found === true
  const account = found ? shown.account : null
  const hasProjects = projects.length > 0
  useEffect(() => {
    if (account && hasProjects) onDone()
  }, [account, hasProjects, onDone])

  const check = () => {
    setChecked((now) => ({ kind: 'checking', last: resultOf(now) ?? initial }))
    api.checkCopilot().then(
      (result) => {
        if (mounted.current) setChecked({ kind: 'result', result })
      },
      (failure: unknown) => {
        if (mounted.current) setChecked({ kind: 'failed', message: errorMessage(failure) })
      },
    )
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
      <p className="setup-lead">Wocai uses GitHub Copilot CLI for the agents and the Assistant. Three steps.</p>
      <ol className="setup-steps">
        <Step
          number={1}
          title="Install Copilot CLI"
          state={found ? 'done' : 'current'}
          summary={<p className="setup-summary">{found && shown.message}</p>}
        >
          {checked.kind === 'checking' && (
            <p className="setup-message" role="status">
              Checking Copilot CLI…
            </p>
          )}
          {checked.kind === 'result' && (
            <p className="setup-message" role="alert">
              {checked.result.message}
            </p>
          )}
          {checked.kind === 'failed' && (
            <p className="setup-message" role="alert">
              Wocai could not check Copilot CLI: {checked.message}
            </p>
          )}
          <p className="setup-summary">Install it with one of these commands in a terminal:</p>
          <ul className="setup-commands">
            {INSTALL_COMMANDS.map((command) => (
              <li key={command}>
                <code>{command}</code>
              </li>
            ))}
          </ul>
          <p className="setup-summary">If Copilot CLI is not on the PATH, set its path in Settings.</p>
          <div className="setup-actions">
            <button type="button" className="wc-btn primary lg" disabled={checked.kind === 'checking'} onClick={check}>
              Check again
            </button>
            <button type="button" className="link" onClick={() => onOpenSettings('copilot')}>
              Set the path in Settings
            </button>
          </div>
        </Step>

        <Step
          number={2}
          title="Sign in to Copilot"
          state={account ? 'done' : found ? 'current' : 'later'}
          summary={<p className="setup-summary">{account && `Signed in as ${account}`}</p>}
        >
          <CopilotSignIn onSignedIn={check} />
        </Step>

        <Step number={3} title="Create your first project" state={account ? 'current' : 'later'} summary={null}>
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
            <button type="button" className="link" onClick={onDone}>
              Open an existing project
            </button>
          </div>
        </Step>
      </ol>
      <div className="setup-actions setup-skip">
        <button type="button" className="link" onClick={onDone}>
          Skip setup
        </button>
        <button type="button" className="link" onClick={() => onOpenSettings('copilot')}>
          Open Settings → Copilot
        </button>
      </div>
    </main>
  )
}

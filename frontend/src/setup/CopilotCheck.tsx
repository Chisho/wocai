import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Check } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { CopilotCheckResult } from '../api/runTypes'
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

/** What the screen knows: the check runs, it found Copilot, it did not, or
 *  the request itself failed. */
type Checked =
  | { kind: 'checking' }
  | { kind: 'result'; result: CopilotCheckResult }
  | { kind: 'failed'; message: string }

/**
 * The first-run screen (SPEC §14, copilot-local design §9.1): Wocai needs
 * Copilot CLI, and nothing else. The screen checks Copilot when it opens
 * (`GET /copilot/check`, `copilot --version` only, no request spent). When
 * that first check finds it, the screen is not necessary: `onFound`, and
 * the app shows the projects. Else it shows what is wrong, the install
 * commands and "Check again"; when a check then finds Copilot, step 2
 * creates the first project and opens it (`onOpen`). "Skip setup" goes to
 * the projects at any time (`onSkip`).
 */
export function CopilotCheck({
  onFound,
  onOpen,
  onSkip,
}: {
  onFound: () => void
  onOpen: (projectId: string) => void
  onSkip: () => void
}) {
  const pushToast = useToastStore((s) => s.push)
  const [checked, setChecked] = useState<Checked>({ kind: 'checking' })
  const [projectName, setProjectName] = useState('first-project')
  // True once a check showed a problem: from then on the screen stays, so
  // that a Copilot found later leads to the first project.
  const [problemShown, setProblemShown] = useState(false)
  // The answer of a screen that has gone (a skip during the check) changes nothing.
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const check = useCallback(() => {
    setChecked({ kind: 'checking' })
    api.checkCopilot().then(
      (result) => {
        if (!mounted.current) return
        if (result.found && !problemShown) {
          onFound()
          return
        }
        if (!result.found) setProblemShown(true)
        setChecked({ kind: 'result', result })
      },
      (failure: unknown) => {
        if (!mounted.current) return
        setProblemShown(true)
        setChecked({ kind: 'failed', message: errorMessage(failure) })
      },
    )
  }, [onFound, problemShown])

  // One check when the screen opens; the next ones come from "Check again".
  const started = useRef(false)
  useEffect(() => {
    if (started.current) return
    started.current = true
    check()
  }, [check])

  const createProject = async () => {
    try {
      const { id } = await api.createProject(projectName)
      onOpen(id)
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  const found = checked.kind === 'result' && checked.result.found
  const skip = (
    <button type="button" className="link setup-skip" onClick={onSkip}>
      Skip setup
    </button>
  )

  if (checked.kind === 'checking' && !problemShown) {
    return (
      <main className="setup">
        <h1 className="setup-heading">Set up Wocai</h1>
        <p className="setup-lead" role="status">
          Checking Copilot CLI…
        </p>
        {skip}
      </main>
    )
  }

  return (
    <main className="setup">
      <h1 className="setup-heading">Set up Wocai</h1>
      <p className="setup-lead">Wocai uses GitHub Copilot CLI for the agents and the Assistant. Two steps.</p>
      <ol className="setup-steps">
        <Step
          number={1}
          title="Install Copilot CLI"
          state={found ? 'done' : 'current'}
          summary={<p className="setup-summary">{found && checked.result.message}</p>}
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
          <p className="setup-summary">
            Then start <code>copilot</code> one time in a terminal and sign in. If Copilot CLI is not on the PATH, set
            its path in Settings → Copilot.
          </p>
          <div className="setup-actions">
            <button type="button" className="wc-btn primary lg" disabled={checked.kind === 'checking'} onClick={check}>
              Check again
            </button>
          </div>
        </Step>

        <Step number={2} title="Create your first project" state={found ? 'current' : 'later'} summary={null}>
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
      {skip}
    </main>
  )
}

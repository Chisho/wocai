import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Check } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { CopilotCheckResult } from '../api/runTypes'
import type { SectionId } from '../settings/SettingsSheet'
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
 *  request itself failed. */
type Checked =
  | { kind: 'checking' }
  | { kind: 'result'; result: CopilotCheckResult }
  | { kind: 'failed'; message: string }

/**
 * The Copilot check page (SPEC §14, copilot-local design §9.1). The app
 * opens it only when its first check, which runs in the background while
 * the projects show, did not find Copilot CLI (`initial`). The page shows
 * what is wrong, the install commands, a link to Settings → Copilot (the
 * path to Copilot CLI) and "Check again". When a later check finds Copilot
 * and the user has no project yet, step 2 creates the first project and
 * opens it (`onOpen`); with projects, the page closes (`onDone`).
 * "Skip setup" closes it at any time (`onDone`).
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

  const found = checked.kind === 'result' && checked.result.found
  const hasProjects = projects.length > 0
  useEffect(() => {
    if (found && hasProjects) onDone()
  }, [found, hasProjects, onDone])

  const check = () => {
    setChecked({ kind: 'checking' })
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
            Then start <code>copilot</code> one time in a terminal and sign in. If Copilot CLI is not on the PATH,
            set its path in Settings.
          </p>
          <div className="setup-actions">
            <button type="button" className="wc-btn primary lg" disabled={checked.kind === 'checking'} onClick={check}>
              Check again
            </button>
            <button type="button" className="link" onClick={() => onOpenSettings('copilot')}>
              Set the path in Settings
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
            <button type="button" className="link" onClick={onDone}>
              Open an existing project
            </button>
          </div>
        </Step>
      </ol>
      <button type="button" className="link setup-skip" onClick={onDone}>
        Skip setup
      </button>
    </main>
  )
}

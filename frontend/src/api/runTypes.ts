import type { components } from './generated'
import type { Wire } from './wire'

// The wire types of the app settings, the Copilot check and the runs. Every
// shape traces back to `generated.ts` (TASK-051 A3) — see `wire.ts` for what
// `Wire<T>` restores and why.

/** The app settings (`config/app.json`): the Copilot settings, the script
 *  rails and the history caps (copilot-local design §9.1). */
export type Defaults = Wire<components['schemas']['Defaults']>
export type AppSettings = Wire<components['schemas']['AppSettings']>

/** `GET /api/runtime`: the absolute path of the projects root on this
 *  computer, for the `vscode://file/` links. */
export type RuntimeView = Wire<components['schemas']['RuntimeView']>

/** `POST /api/copilot/check`: what `copilot --version` showed, and the
 *  stored account. The check sends no prompt, so it spends no Copilot
 *  request. */
export type CopilotCheckResult = components['schemas']['CopilotCheck']

/** The sign-in to Copilot (SPEC §8): `GET`, `POST` and `DELETE
 *  /api/copilot/login`. `url` and `code` are there only while `waiting`. */
export type CopilotLoginState = components['schemas']['LoginState']

export type StageStatus = components['schemas']['StageState']['status']
export type RunStatus = components['schemas']['RunView']['status']

/** How a stage ended, machine-readable. The sentence a human reads stays in
 *  `StageState.reason`; this is what a UI picks its label from. */
export type EndedBy = NonNullable<components['schemas']['StageState']['ended_by']>

/** SPEC §11's script rails, resolved at every stage's start (BUG-006). */

export type StageState = Wire<components['schemas']['StageState']>
export type RunView = Wire<components['schemas']['RunView']>

/** What a stage run is and what it copied (Pass 8): on `RunView.stage_run`
 *  of a run of kind `stage`, and null on every other run. */
export type StageRunRecord = Wire<components['schemas']['StageRunRecord']>

/** What a stage run of one stage would use, or why it cannot start: the
 *  answer of the plan route, a read with no write. */
export type StageRunPlan = Wire<components['schemas']['StageRunPlan']>

/** Why an Output is stale (Pass 8, SPEC §7): derived by the server when it
 *  reads the canvas, never stored. On `NodeView.stale`. */
export type StaleNote = Wire<components['schemas']['StaleNote']>

/** `agent.json` as the inspector edits it: the Copilot model and the time
 *  limit of the agent's stages (null: the app default), and the output
 *  template. */
export type AgentSettingsView = Wire<components['schemas']['AgentSettingsBody']>

/** One entry of an agent's output template (SPEC §2, D2): a file name
 *  relative to its run folder, and a one-line description. */
export type OutputEntry = Wire<components['schemas']['OutputEntry']>

export type RunListView = Wire<components['schemas']['RunListView']>

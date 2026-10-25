import type { components } from './generated'
import type { Wire } from './wire'

// Phase 2 wire types: the model registry, app settings, and runs. Every
// shape traces back to `generated.ts` (TASK-051 A3) — see `wire.ts` for what
// `Wire<T>` restores and why.

/**
 * What the frontend may see: everything except the key, and no fragment of
 * it. SPEC §8 says keys are "never sent to the frontend" — there is
 * deliberately no `key_hint`, no masked string, no last-4: a value the UI
 * never receives is a value the UI can never leak.
 */
export type ModelView = Wire<components['schemas']['ModelView']>

/**
 * The POST/PATCH body for a model entry — a genuine request body, not
 * `Wire`-d: every field is optional by design. On a PATCH, an ABSENT
 * `api_key` means "keep the stored key"; `toModelPayload` is the only place
 * that decides whether to include it.
 */
export type ModelPayload = components['schemas']['ModelRequest']

/** USD per million tokens (R3). The cost is calculated where it shows
 *  (`money.ts`), never stored; a model with no prices shows `—`. */
export type Prices = Wire<components['schemas']['Prices']>

export type Defaults = Wire<components['schemas']['Defaults']>
export type AppSettings = Wire<components['schemas']['AppSettings']>
export type RuntimeView = Wire<components['schemas']['RuntimeView']>
export type Usage = Wire<components['schemas']['Usage']>

export type StageStatus = components['schemas']['StageState']['status']
export type RunStatus = components['schemas']['RunView']['status']

/** How a stage ended, machine-readable. The sentence a human reads stays in
 *  `StageState.reason`; this is what a UI picks a hard-stop message from. */
export type EndedBy = NonNullable<components['schemas']['StageState']['ended_by']>

/** SPEC §11's two rails. A record of what a run's latest stage ran under,
 *  not a live setting — app.json can change without rewriting it. */
export type Budget = Wire<components['schemas']['Budget']>

/** SPEC §11's script rails, resolved at every stage's start (BUG-006). */
export type ScriptLimits = Wire<components['schemas']['ScriptLimits']>

/** The masking rails (Phase 8D, R12): when the tool loop clears old tool
 *  results from what it sends to the model. Under `defaults.masking` in
 *  app.json; a run records the ones its latest stage ran under. */
export type Masking = Wire<components['schemas']['Masking']>

/** One clearing of old tool results in a stage (Phase 8D). */
export type MaskRecord = Wire<components['schemas']['MaskRecord']>

/** The compaction rails (Pass 7): when the tool loop replaces old messages of
 *  a request with a model-written summary. Under `defaults.compaction` in
 *  app.json; a run records the ones its latest stage ran under. */
export type Compaction = Wire<components['schemas']['Compaction']>

/** One compaction attempt in a stage: numbers and short codes, never the
 *  summary text. */
export type CompactionRecord = Wire<components['schemas']['CompactionRecord']>

/** A compaction of a stage, with the attempt it happened in. */
export type StageCompaction = Wire<components['schemas']['StageCompaction']>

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

export type AgentSettingsView = Wire<components['schemas']['AgentSettingsBody']>

/** One entry of an agent's output template (SPEC §2, D2): a file name
 *  relative to its run folder, and a one-line description. */
export type OutputEntry = Wire<components['schemas']['OutputEntry']>
export type TestConnectionResult = Wire<components['schemas']['TestConnectionResult']>

export type ModelListView = Wire<components['schemas']['ModelListView']>
export type RunListView = Wire<components['schemas']['RunListView']>

import type { ModelView } from '../api/runTypes'

export type SetupStep = 'model' | 'assistant' | 'project'

/**
 * Whether the setup screen shows, decided once per session (BUG-029):
 * `pending` until the models and the user's settings have loaded, then
 * `active` when setup is necessary or `done` when it is not. Saving the
 * Assistant's model in step 2 makes `needsSetup` false while the user still
 * has step 3 to do — so `active` is a latch that only "Create and open" or a
 * skip clears, by setting `done` in App.
 */
export type SetupPhase = 'pending' | 'active' | 'done'

export function decideSetup(
  phase: SetupPhase,
  loaded: boolean,
  models: ModelView[],
  assistantModel: string | null,
): SetupPhase {
  if (phase !== 'pending' || !loaded) return phase
  return needsSetup(models, assistantModel) ? 'active' : 'done'
}

/** SPEC §14: one model, and this user's Assistant model (R2), are the
 *  required steps. There is no sign-in: Wocai has one user. When a model
 *  exists and the Assistant's model is not chosen, setup starts at step 2. */
export function needsSetup(models: ModelView[], assistantModel: string | null): boolean {
  return models.length === 0 || assistantModel === null
}

export function setupStep(models: ModelView[], assistantModel: string | null): SetupStep {
  if (models.length === 0) return 'model'
  if (assistantModel === null) return 'assistant'
  return 'project'
}

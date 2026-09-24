import type { AppSettings, ModelView } from '../api/runTypes'

export type SetupStep = 'model' | 'assistant' | 'project'

/**
 * Whether the setup screen is shown, decided once per session (BUG-029):
 * `pending` until the app store has loaded, then `active` when setup is
 * needed or `done` when it is not. Saving the Assistant's model in step 2
 * makes `needsSetup` false while the user still has step 3 to do — so
 * `active` is a latch that only "Create and open" or a skip clears, by
 * setting `done` in App. A config reset on a used install still re-shows
 * setup: the decision is taken fresh on every load of the app.
 */
export type SetupPhase = 'pending' | 'active' | 'done'

export function decideSetup(
  phase: SetupPhase,
  loaded: boolean,
  models: ModelView[],
  settings: AppSettings | null,
): SetupPhase {
  if (phase !== 'pending' || !loaded) return phase
  return needsSetup(models, settings) ? 'active' : 'done'
}

/** SPEC §14: one model and the Assistant's model are the required steps. */
export function needsSetup(models: ModelView[], settings: AppSettings | null): boolean {
  return models.length === 0 || settings === null || settings.assistant_model === null
}

export function setupStep(models: ModelView[], settings: AppSettings | null): SetupStep {
  if (models.length === 0) return 'model'
  if (settings === null || settings.assistant_model === null) return 'assistant'
  return 'project'
}

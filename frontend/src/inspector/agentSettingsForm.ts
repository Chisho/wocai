import type { AgentSettingsView } from '../api/runTypes'

/**
 * The PATCH body for a model change alone (D2's partial-merge design:
 * `UpdateAgentSettings` only touches the fields present in the body). Never
 * `budgets` or `outputs` — a model edit must not resend, and so risk
 * clobbering, an output template or budget change made elsewhere (the
 * Assistant, VS Code, another pane) since this pane last loaded.
 */
export function modelPatch(model: string | null): Partial<AgentSettingsView> {
  return { model }
}

/**
 * The PATCH body for a budget change. `budgets` itself is ONE atomic field
 * server-side (`store/commands/agents.py`'s `UpdateAgentSettings.budgets:
 * Budgets` — there is no per-subfield merge inside it, and `Budgets`'s own
 * fields default to `None`), so sending only the changed key would silently
 * null out the other one. This builds the whole object from the currently
 * known values plus the one just-edited key — a whole-object replace of a
 * two-field record, not the same thing as bundling unrelated concerns
 * (`model`/`outputs`) into the same call the way the old, single `save()`
 * used to.
 */
export function budgetsPatch(
  current: AgentSettingsView['budgets'],
  key: keyof AgentSettingsView['budgets'],
  value: number | null,
): Partial<AgentSettingsView> {
  return { budgets: { ...current, [key]: value } }
}

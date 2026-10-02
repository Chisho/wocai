import type { components } from './generated'
import type { Wire } from './wire'
import type { Appearance } from '../design/appearance'

/**
 * The per-user settings (Phase 9, R1): appearance, the Assistant's model and
 * the pinned projects, under `config/users/<author id>/` on the server — not
 * project state, so no history entry. `GET/PATCH /me/settings`.
 */
export type UserSettings = Wire<components['schemas']['UserSettings']>

/** The PATCH body: an absent field keeps the stored value; `assistant_model:
 *  null` clears it. The appearance is always sent whole. */
export type UserSettingsPatch = Omit<components['schemas']['UserSettingsPatch'], 'appearance'> & {
  appearance?: Appearance
}

/** One user's layout of one project: the dockview state (opaque to the
 *  backend) and the Palette mode. `GET/PUT/DELETE /me/layouts/{project}`. */
export type ProjectLayout = Wire<components['schemas']['ProjectLayout']>
export type LayoutView = Wire<components['schemas']['LayoutView']>

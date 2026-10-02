### Task 7: Appearance, the Settings sheet and Setup

**Merge decisions that apply** (see the plan frame, `../phase-9-interface-redesign.md`): the user's review item 1 — when the app-wide memory draft in Settings → Assistant has changes, Escape (and the close button) asks "Discard the changes to the memory?" with Discard and Cancel before the sheet closes. Add a test: change the draft, press Escape, the dialog shows; Cancel keeps the sheet and the draft; Discard closes it.

Contract note: `client.ts` today names the app-wide memory calls `getMemory` and `saveMemory` (not `putMemory`). Both are deleted; their callers (`MemoryDrawer.tsx:93, 100`, `Settings.test.tsx:33`) move to `getMyMemory`/`putMyMemory`.
Contract note: this task also produces `getLayout`, `putLayout` and `deleteLayout` in `client.ts` and `src/api/userTypes.ts`. Task 8 uses them, so Task 8 runs after this task (the frame lists Task 8 as needing only Tasks 1 and 2). Both tasks also edit `App.tsx` and `App.test.tsx`.
Contract note (from the coordinator): `useUserStore.load()` runs at app start, in `App.tsx` beside `appStore.load()`; `load`, `patch`, `pin` and `unpin` return promises. `SettingsSheet` takes `initialSection?: SectionId`; `App.openSettings(section?: SectionId)` passes it, so Task 12's "Manage models…" can open Settings → Models. The panels get `openSettings` itself (`onOpenSettings: (section?: SectionId) => void`): the two buttons that called it with their click event (`Greeting.tsx:14`, `AgentSettings.tsx:213`) now name their section.
Contract note: the screens of this task use the shared classes of Task 1 (`.wc-btn`, `.wc-icon-btn`, `.wc-seg`); they add no button or segmented-control style of their own.
Contract note: R18 makes Settings → History editable. Today the History caps are read-only rows; this task makes them number fields saved with the shared settings (`PUT /config/app`).

**Agent:** frontend-developer.

**Files:**
- Create: `frontend/src/api/userTypes.ts`, `frontend/src/store/userStore.ts`, `frontend/src/design/SegmentedControl.tsx`, `frontend/src/settings/SettingsSheet.tsx`, `frontend/src/settings/AppearanceSection.tsx`, `frontend/src/settings/ModelsSection.tsx`, `frontend/src/settings/AssistantSection.tsx`, `frontend/src/settings/SharedSections.tsx`, `frontend/src/settings/sharedSettings.ts`
- Delete: `frontend/src/settings/Settings.tsx`, `frontend/src/settings/Settings.test.tsx`
- Modify: `frontend/src/api/client.ts:12-24, 176-185` and the end of the `api` object (`:321-323`), `frontend/src/api/runTypes.ts:16-23` (`Prices`)
- Modify: `frontend/src/settings/modelForm.ts` (prices, `hostOf`), `frontend/src/settings/ModelForm.tsx:232-245` (the price fields)
- Modify: `frontend/src/setup/setup.ts` (rewrite), `frontend/src/setup/Setup.tsx` (rewrite)
- Modify: `frontend/src/App.tsx:9, 25, 30-51, 53-82, 97-109, 164-185, 232-236`
- Modify: `frontend/src/assistant/AssistantPanel.tsx:5, 22-25, 30, 37`, `frontend/src/assistant/Greeting.tsx:1-4, 14`, `frontend/src/assistant/MemoryDrawer.tsx:86-112`
- Modify: `frontend/src/inspector/Inspector.tsx:157-161`, `frontend/src/inspector/AgentSettings.tsx:29-34, 213`, `frontend/src/shell/Layout.tsx:43-46`
- Modify: `frontend/src/app.css` (section "Settings screen" and section "First-run setup", rules named in Step 8)
- Test: `frontend/src/store/userStore.test.ts` (new), `frontend/src/settings/AppearanceSection.test.tsx` (new), `frontend/src/settings/SettingsSheet.test.tsx` (new), `frontend/src/settings/ModelForm.test.tsx` (rewrite), `frontend/src/settings/modelForm.test.ts` (extend), `frontend/src/setup/setup.test.ts` (rewrite), `frontend/src/api/client.test.ts` (extend), `frontend/src/store/appStore.test.ts:17, 25, 44, 47`, `frontend/src/App.test.tsx`, `frontend/src/assistant/AssistantPanel.test.tsx:6-30, 64`, `frontend/src/inspector/Inspector.test.tsx:95, 111`

**Interfaces:**
- Consumes: Task 1 (`applyAppearance`, `Appearance`, `ACCENTS`, `TEXT_SIZES`, `DEFAULT_APPEARANCE`, the classes `.wc-btn`, `.wc-icon-btn`, `.wc-seg`, `.visually-hidden`, `lucide-react`); Task 2 (`GET/PATCH /me/settings`, `PUT/DELETE /me/pins/{p}`, `GET/PUT/DELETE /me/layouts/{p}`, `GET/PUT /me/memory`, schemas `UserSettings`, `UserSettingsPatch`, `ProjectLayout`, `LayoutView`, `MemoryText` in `generated.ts`; `AppSettings` without `assistant_model`); Task 5 (`ModelView.prices`, `ModelRequest.prices`, schema `Prices`).
- Produces: `src/store/userStore.ts` `useUserStore` with `settings: UserSettings | null`, `load()`, `patch(p)`, `pin(project)`, `unpin(project)`; `src/api/client.ts` `getMySettings`, `patchMySettings`, `pinProject`, `unpinProject`, `getLayout`, `putLayout`, `deleteLayout`, `getMyMemory`, `putMyMemory`; `src/api/userTypes.ts` `UserSettings`, `UserSettingsPatch`, `ProjectLayout`, `LayoutView`; `src/api/runTypes.ts` `Prices`; `src/settings/SettingsSheet.tsx` `SettingsSheet({ initialSection?, onClose })`, `type SectionId = 'appearance' | 'models' | 'assistant' | 'run-defaults' | 'masking' | 'history'`, the empty `[data-slot="account"]`; `App.openSettings(section?: SectionId)`, and `onOpenSettings: (section?: SectionId) => void` on `Layout`, `Inspector`, `AgentSettings`, `AssistantPanel` and `Greeting`; `src/settings/AppearanceSection.tsx` `AppearanceSection`; `src/design/SegmentedControl.tsx` `SegmentedControl`, `nextIndex`; `src/settings/modelForm.ts` `hostOf(baseUrl)`; `src/setup/setup.ts` `decideSetup(phase, loaded, models, assistantModel)`, `needsSetup(models, assistantModel)`, `setupStep(models, assistantModel)`; CSS classes `.form-group`, `.form-group-title`, `.form-row`, `.form-label`, `.form-help`, `.form-note`, `.form-problem`, `.form-actions`, `.swatches`, `.swatch-<accent>`.

- [ ] **Step 1: Make the fixtures match the regenerated types**

Tasks 2 and 5 regenerated `generated.ts`: `AppSettings` has no `assistant_model` and `ModelView` has `prices`. Run these from `frontend/` (each one changes a file only when the old text is still there):

```bash
sed -i '/^  assistant_model: /d' src/App.test.tsx src/assistant/AssistantPanel.test.tsx
sed -i -E "s/assistant_model: (null|'m'), //" src/store/appStore.test.ts
sed -i -E 's/context_window: null \}/context_window: null, prices: null }/' src/inspector/Inspector.test.tsx
grep -q 'prices: null' src/App.test.tsx || sed -i '/^  context_window: null,$/a\  prices: null,' src/App.test.tsx
grep -q 'prices: null' src/settings/modelForm.test.ts || sed -i '/^  context_window: null,$/a\  prices: null,' src/settings/modelForm.test.ts
```

In `src/store/appStore.test.ts` replace the two `assistant_model` assertions (`:25` and `:47`) with `expect(useAppStore.getState().settings?.version).toBe(1)`.

Check: `grep -rn "assistant_model" src --include=*.ts --include=*.tsx | grep -v generated.ts` lists only lines that this task rewrites below (`App.tsx`, `AssistantPanel.tsx`, `Settings.tsx`, `Settings.test.tsx`, `setup/*`). `grep -rn "context_window: null }" src` prints nothing.

- [ ] **Step 2: Write the failing tests**

`frontend/src/store/userStore.test.ts` (new):

```ts
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError, api } from '../api/client'
import type { UserSettings } from '../api/userTypes'
import { applyAppearance } from '../design/appearance'
import { useToastStore } from './toastStore'
import { useUserStore } from './userStore'

const USER: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  assistant_model: 'zai',
  pins: [],
}
const root = document.documentElement

beforeEach(() => {
  useUserStore.setState({ settings: null })
  useToastStore.getState().reset()
})

afterEach(() => {
  vi.restoreAllMocks()
  for (const name of ['data-theme', 'data-accent', 'data-text-size']) root.removeAttribute(name)
})

describe('userStore', () => {
  it('loads the settings and applies the appearance to <html>', async () => {
    vi.spyOn(api, 'getMySettings').mockResolvedValue({
      ...USER,
      appearance: { theme: 'dark', accent: 'purple', text_size: 'large' },
    })
    await useUserStore.getState().load()
    expect(useUserStore.getState().settings?.assistant_model).toBe('zai')
    expect(root.getAttribute('data-theme')).toBe('dark')
    expect(root.getAttribute('data-accent')).toBe('purple')
    expect(root.getAttribute('data-text-size')).toBe('large')
  })

  it('a failed load keeps no settings and says why in a toast', async () => {
    vi.spyOn(api, 'getMySettings').mockRejectedValue(new ApiError(500, 'invalid_settings', 'The settings file is not valid.'))
    await useUserStore.getState().load()
    expect(useUserStore.getState().settings).toBeNull()
    expect(useToastStore.getState().toasts.map((t) => t.message)).toEqual(['The settings file is not valid.'])
  })

  it('applies a new appearance at once, before the server answers', async () => {
    useUserStore.setState({ settings: USER })
    const next = { theme: 'light', accent: 'green', text_size: 'small' } as const
    let answer: (value: UserSettings) => void = () => {}
    const patch = vi
      .spyOn(api, 'patchMySettings')
      .mockImplementation(() => new Promise<UserSettings>((resolve) => (answer = resolve)))
    const done = useUserStore.getState().patch({ appearance: next })
    expect(root.getAttribute('data-accent')).toBe('green')
    expect(root.getAttribute('data-theme')).toBe('light')
    expect(useUserStore.getState().settings?.appearance).toEqual(next)
    answer({ ...USER, appearance: next })
    await done
    expect(patch).toHaveBeenCalledWith({ appearance: next })
    expect(useUserStore.getState().settings).toEqual({ ...USER, appearance: next })
  })

  it('puts the old appearance back, and says why, when the server refuses', async () => {
    useUserStore.setState({ settings: USER })
    applyAppearance(USER.appearance)
    vi.spyOn(api, 'patchMySettings').mockRejectedValue(new ApiError(500, 'internal', 'The settings were not saved.'))
    await useUserStore.getState().patch({ appearance: { theme: 'dark', accent: 'pink', text_size: 'larger' } })
    expect(useUserStore.getState().settings).toEqual(USER)
    expect(root.hasAttribute('data-theme')).toBe(false)
    expect(root.getAttribute('data-accent')).toBe('blue')
    expect(root.getAttribute('data-text-size')).toBe('default')
    expect(useToastStore.getState().toasts.map((t) => t.message)).toEqual(['The settings were not saved.'])
  })

  it('sends only the Assistant model when that is what changes, and keeps the answer', async () => {
    useUserStore.setState({ settings: USER })
    const patch = vi.spyOn(api, 'patchMySettings').mockResolvedValue({ ...USER, assistant_model: null })
    await useUserStore.getState().patch({ assistant_model: null })
    expect(patch).toHaveBeenCalledWith({ assistant_model: null })
    expect(useUserStore.getState().settings?.assistant_model).toBeNull()
  })

  it('pins and unpins through the server, and keeps its answer', async () => {
    useUserStore.setState({ settings: USER })
    vi.spyOn(api, 'pinProject').mockResolvedValue({ ...USER, pins: ['demo'] })
    vi.spyOn(api, 'unpinProject').mockResolvedValue(USER)
    await useUserStore.getState().pin('demo')
    expect(api.pinProject).toHaveBeenCalledWith('demo')
    expect(useUserStore.getState().settings?.pins).toEqual(['demo'])
    await useUserStore.getState().unpin('demo')
    expect(api.unpinProject).toHaveBeenCalledWith('demo')
    expect(useUserStore.getState().settings?.pins).toEqual([])
  })
})
```

`frontend/src/settings/AppearanceSection.test.tsx` (new):

```tsx
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { UserSettings } from '../api/userTypes'
import { useUserStore } from '../store/userStore'
import { AppearanceSection } from './AppearanceSection'

const USER: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  assistant_model: 'zai',
  pins: [],
}

const patch = () => vi.mocked(api.patchMySettings)

beforeEach(() => {
  useUserStore.setState({ settings: USER })
  vi.spyOn(api, 'patchMySettings').mockImplementation(async (sent) => ({
    ...USER,
    appearance: sent.appearance ?? USER.appearance,
  }))
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  for (const name of ['data-theme', 'data-accent', 'data-text-size']) document.documentElement.removeAttribute(name)
})

describe('AppearanceSection', () => {
  it('shows the stored choices: Automatic, Blue, Default', () => {
    render(<AppearanceSection />)
    const theme = screen.getByRole('radiogroup', { name: 'Appearance' })
    expect(within(theme).getByRole('radio', { name: 'Automatic' }).getAttribute('aria-checked')).toBe('true')
    const accent = screen.getByRole('radiogroup', { name: 'Accent color' })
    expect(within(accent).getAllByRole('radio').map((r) => r.getAttribute('aria-label'))).toEqual([
      'Blue',
      'Purple',
      'Pink',
      'Orange',
      'Green',
      'Graphite',
    ])
    expect(within(accent).getByRole('radio', { name: 'Blue' }).getAttribute('aria-checked')).toBe('true')
    const size = screen.getByRole('radiogroup', { name: 'Text size' })
    expect(within(size).getAllByRole('radio').map((r) => r.textContent)).toEqual(['Small', 'Default', 'Large', 'Larger'])
  })

  it('a choice is saved at once, with the whole appearance, and applied to <html>', async () => {
    render(<AppearanceSection />)
    fireEvent.click(screen.getByRole('radio', { name: 'Dark' }))
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { theme: 'dark', accent: 'blue', text_size: 'default' } })
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')

    fireEvent.click(screen.getByRole('radio', { name: 'Purple' }))
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { theme: 'dark', accent: 'purple', text_size: 'default' } })

    fireEvent.click(screen.getByRole('radio', { name: 'Larger' }))
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { theme: 'dark', accent: 'purple', text_size: 'larger' } })
    expect(document.documentElement.getAttribute('data-text-size')).toBe('larger')
  })

  it('each group is one Tab stop; the arrow keys move the choice and the focus', () => {
    render(<AppearanceSection />)
    const blue = screen.getByRole('radio', { name: 'Blue' })
    expect(blue.tabIndex).toBe(0)
    expect(screen.getByRole('radio', { name: 'Purple' }).tabIndex).toBe(-1)
    blue.focus()
    fireEvent.keyDown(blue, { key: 'ArrowLeft' })
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { theme: 'auto', accent: 'graphite', text_size: 'default' } })
    expect(document.activeElement).toBe(screen.getByRole('radio', { name: 'Graphite' }))

    const automatic = screen.getByRole('radio', { name: 'Automatic' })
    fireEvent.keyDown(automatic, { key: 'Home' })
    expect(patch()).toHaveBeenLastCalledWith({ appearance: { theme: 'light', accent: 'graphite', text_size: 'default' } })
    expect(document.activeElement).toBe(screen.getByRole('radio', { name: 'Light' }))
  })
})
```

`frontend/src/settings/SettingsSheet.test.tsx` (new; it takes over the three Masking tests of the deleted `Settings.test.tsx`):

```tsx
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api } from '../api/client'
import type { AppSettings, ModelView } from '../api/runTypes'
import type { UserSettings } from '../api/userTypes'
import { useAppStore } from '../store/appStore'
import { useUserStore } from '../store/userStore'
import { SettingsSheet, type SectionId } from './SettingsSheet'

const SHARED: AppSettings = {
  version: 1,
  defaults: {
    stage_token_budget: null,
    max_iterations: 40,
    script_timeout_s: 60,
    script_memory_cap_mb: 1024,
    script_output_cap_bytes: 65536,
    history_max_entries: 2000,
    history_max_bytes: 268435456,
    history_blob_cap_bytes: 10485760,
    history_mirror_cap_bytes: 1048576,
    masking: { enabled: true, trigger_ratio: 0.6, keep_recent: 5, min_clear_tokens: 20000 },
  },
}

const MODEL: ModelView = {
  label: 'zai',
  base_url: 'https://api.z.ai/api/coding/paas/v4',
  model: 'glm-5.3-flash',
  key_set: true,
  key_file: null,
  temperature: 0.2,
  max_tokens: 4096,
  context_window: 128000,
  prices: null,
}

const OTHER: ModelView = { ...MODEL, label: 'other', model: 'glm-other' }

const USER: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  assistant_model: 'zai',
  pins: [],
}

beforeEach(() => {
  useUserStore.setState({ settings: USER })
  useAppStore.setState({ models: [MODEL, OTHER] })
  vi.spyOn(api, 'listModels').mockResolvedValue({ models: [MODEL, OTHER] })
  vi.spyOn(api, 'getAppSettings').mockResolvedValue(SHARED)
  vi.spyOn(api, 'getMyMemory').mockResolvedValue({ text: '' })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function renderSheet(initialSection?: SectionId) {
  const onClose = vi.fn()
  const save = vi.spyOn(api, 'saveAppSettings').mockImplementation(async (sent) => sent)
  render(<SettingsSheet initialSection={initialSection} onClose={onClose} />)
  return { onClose, save }
}

const open = (section: string) => fireEvent.click(screen.getByRole('button', { name: section }))
const saveButton = () => screen.getByRole('button', { name: 'Save shared settings' })

describe('SettingsSheet', () => {
  it('opens on Appearance, with six sections in the sidebar and an empty account slot', () => {
    renderSheet()
    const nav = screen.getByRole('navigation', { name: 'Settings sections' })
    expect(Array.from(nav.querySelectorAll('button')).map((b) => b.textContent)).toEqual([
      'Appearance',
      'Models',
      'Assistant',
      'Run defaults',
      'Masking',
      'History',
    ])
    expect(screen.getByRole('button', { name: 'Appearance' }).getAttribute('aria-current')).toBe('true')
    expect(screen.getByRole('heading', { level: 1, name: 'Appearance' })).toBeTruthy()
    const slot = nav.querySelector('[data-slot="account"]')
    expect(slot).not.toBeNull()
    expect(slot?.childElementCount).toBe(0)
  })

  it('shows the section chosen in the sidebar', async () => {
    renderSheet()
    open('Models')
    expect(screen.getByRole('heading', { level: 1, name: 'Models' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Models' }).getAttribute('aria-current')).toBe('true')
    expect(await screen.findByText('glm-5.3-flash · api.z.ai · key stored')).toBeTruthy()
  })

  it('opens on the section it is given', () => {
    renderSheet('models')
    expect(screen.getByRole('heading', { level: 1, name: 'Models' })).toBeTruthy()
  })

  it('closes with its close button and with Escape', () => {
    const { onClose } = renderSheet()
    fireEvent.click(screen.getByRole('button', { name: 'Close settings' }))
    expect(onClose).toHaveBeenCalledTimes(1)
    fireEvent.keyDown(screen.getByRole('heading', { level: 1 }), { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(2)
  })

  it('Assistant: choosing a model writes the user setting, not the shared settings', async () => {
    const patch = vi.spyOn(api, 'patchMySettings').mockResolvedValue({ ...USER, assistant_model: 'other' })
    const { save } = renderSheet('assistant')
    fireEvent.change(screen.getByLabelText(/^Assistant model/), { target: { value: 'other' } })
    await vi.waitFor(() => expect(patch).toHaveBeenCalledWith({ assistant_model: 'other' }))
    expect(save).not.toHaveBeenCalled()
  })

  it('History: the caps are editable and saved with the shared settings (R18)', async () => {
    const { save } = renderSheet('history')
    const entries = (await screen.findByLabelText(/^Max entries/)) as HTMLInputElement
    expect(entries.value).toBe('2000')
    fireEvent.change(entries, { target: { value: '500' } })
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.history_max_entries).toBe(500)
  })

  it('keeps an unsaved shared draft while the user moves between sections', async () => {
    const { save } = renderSheet('run-defaults')
    fireEvent.change(await screen.findByLabelText(/^Max loop iterations/), { target: { value: '12' } })
    open('Masking')
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.max_iterations).toBe(12)
  })
})

describe('SettingsSheet, the Masking section', () => {
  it('shows the stored values and saves the whole document with the changed one', async () => {
    const { save } = renderSheet('masking')
    const ratio = (await screen.findByLabelText(/^Clear when the context is this full/)) as HTMLInputElement
    expect(ratio.value).toBe('0.6')
    expect((screen.getByLabelText('Clear old tool results') as HTMLInputElement).checked).toBe(true)
    expect(saveButton()).toHaveProperty('disabled', true)

    fireEvent.change(ratio, { target: { value: '0.75' } })
    fireEvent.click(screen.getByLabelText('Clear old tool results'))
    expect(saveButton()).toHaveProperty('disabled', false)
    fireEvent.click(saveButton())

    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0]).toEqual({
      ...SHARED,
      defaults: {
        ...SHARED.defaults,
        masking: { enabled: false, trigger_ratio: 0.75, keep_recent: 5, min_clear_tokens: 20000 },
      },
    })
  })

  it('saves a small ratio the server accepts (no floor above 0)', async () => {
    const { save } = renderSheet('masking')
    fireEvent.change(await screen.findByLabelText(/^Clear when the context is this full/), { target: { value: '0.01' } })
    fireEvent.click(saveButton())
    await vi.waitFor(() => expect(save).toHaveBeenCalledTimes(1))
    expect(save.mock.calls[0][0].defaults.masking.trigger_ratio).toBe(0.01)
  })

  it('refuses an out-of-range value: it names it and the save stays off', async () => {
    const { save } = renderSheet('masking')
    fireEvent.change(await screen.findByLabelText(/^Keep the last N results/), { target: { value: '0' } })
    expect(screen.getByText(/must be a whole number, at least 1/)).toBeTruthy()
    expect(saveButton()).toHaveProperty('disabled', true)
    fireEvent.click(saveButton())
    expect(save).not.toHaveBeenCalled()
  })
})
```

`frontend/src/settings/ModelForm.test.tsx` (replace the whole file):

```tsx
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ModelPayload, ModelView } from '../api/runTypes'
import { ModelForm } from './ModelForm.tsx'

const STORED: ModelView = {
  label: 'glm',
  base_url: 'https://api.z.ai/api/paas/v4',
  model: 'GLM-5.3-Flash',
  key_set: true,
  key_file: null,
  temperature: 0.2,
  max_tokens: 4096,
  context_window: 128000,
  prices: { input: 0.3, cached_input: 0.03, output: 1.2 },
}

afterEach(cleanup)

function renderEdit(initial: ModelView = STORED) {
  const onSubmit = vi.fn<(payload: ModelPayload) => Promise<void>>(async () => {})
  render(<ModelForm mode="edit" initial={initial} onSubmit={onSubmit} onCancel={() => {}} />)
  const submit = () => fireEvent.submit(screen.getByRole('button', { name: 'Save changes' }).closest('form') as HTMLFormElement)
  return { onSubmit, submit }
}

const field = (label: RegExp) => screen.getByLabelText(label) as HTMLInputElement

describe('ModelForm, the context window field', () => {
  it('names a value that is not a number and does not save it (not a silent null)', () => {
    const { onSubmit, submit } = renderEdit()
    fireEvent.change(field(/^Context window/), { target: { value: '32k' } })
    expect(field(/^Context window/).value).toBe('32k')
    expect(screen.getByText(/Context window must be a whole number/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Save changes' })).toHaveProperty('disabled', true)
    submit()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('sends a whole number that is typed', async () => {
    const { onSubmit, submit } = renderEdit()
    fireEvent.change(field(/^Context window/), { target: { value: '32768' } })
    submit()
    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0]).toMatchObject({ context_window: 32768 })
  })
})

describe('ModelForm, the prices (R3)', () => {
  it('shows the stored prices', () => {
    renderEdit()
    expect(field(/^Input price/).value).toBe('0.3')
    expect(field(/^Cached input price/).value).toBe('0.03')
    expect(field(/^Output price/).value).toBe('1.2')
  })

  it('sends the prices as numbers; a blank cached price is null', async () => {
    const { onSubmit, submit } = renderEdit()
    fireEvent.change(field(/^Input price/), { target: { value: '0.5' } })
    fireEvent.change(field(/^Cached input price/), { target: { value: '' } })
    submit()
    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0].prices).toEqual({ input: 0.5, cached_input: null, output: 1.2 })
  })

  it('clears the stored prices when all three fields are blank', async () => {
    const { onSubmit, submit } = renderEdit()
    for (const label of [/^Input price/, /^Cached input price/, /^Output price/]) {
      fireEvent.change(field(label), { target: { value: '' } })
    }
    submit()
    await vi.waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0].prices).toBeNull()
  })

  it('names a half-filled set of prices and does not save it', () => {
    const { onSubmit, submit } = renderEdit()
    fireEvent.change(field(/^Output price/), { target: { value: '' } })
    expect(screen.getByText(/Give the input and the output price/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Save changes' })).toHaveProperty('disabled', true)
    submit()
    expect(onSubmit).not.toHaveBeenCalled()
  })
})
```

`frontend/src/settings/modelForm.test.ts` — extend the import on line 3 to `import { EMPTY_DRAFT, draftFromView, draftProblem, hostOf, toModelPayload } from './modelForm'` and add at the end:

```ts
describe('the prices', () => {
  const priced = { ...STORED, prices: { input: 0.3, cached_input: null, output: 1.2 } }

  it('round-trips stored prices; a missing cached price shows blank', () => {
    const d = draftFromView(priced)
    expect([d.priceInput, d.priceCached, d.priceOutput]).toEqual(['0.3', '', '1.2'])
    expect(toModelPayload(d, 'edit').prices).toEqual({ input: 0.3, cached_input: null, output: 1.2 })
  })

  it('omits prices on create when all three are blank, and sends null on edit', () => {
    expect('prices' in toModelPayload(draft(), 'create')).toBe(false)
    expect(toModelPayload(draft(), 'edit').prices).toBeNull()
  })

  it('accepts 0, refuses a negative number or text', () => {
    expect(draftProblem(draft({ key: 'k', priceInput: '0', priceOutput: '0' }), 'create')).toBeNull()
    expect(draftProblem(draft({ key: 'k', priceInput: '-1', priceOutput: '1' }), 'create')).toMatch(/A price must be a number/)
    expect(draftProblem(draft({ key: 'k', priceInput: 'cheap', priceOutput: '1' }), 'create')).toMatch(/A price must be a number/)
  })

  it('needs the input and the output price together; a cached price alone is refused', () => {
    expect(draftProblem(draft({ key: 'k', priceInput: '1' }), 'create')).toMatch(/Give the input and the output price/)
    expect(draftProblem(draft({ key: 'k', priceCached: '1' }), 'create')).toMatch(/Give the input and the output price/)
  })
})

describe('hostOf', () => {
  it('gives the host of a base URL, and the text itself when it is not a URL', () => {
    expect(hostOf('https://api.z.ai/api/coding/paas/v4')).toBe('api.z.ai')
    expect(hostOf('http://localhost:8711/v1')).toBe('localhost:8711')
    expect(hostOf('not a url')).toBe('not a url')
  })
})
```

`frontend/src/setup/setup.test.ts` (replace the whole file):

```ts
import { describe, expect, it } from 'vitest'

import type { ModelView } from '../api/runTypes'
import { decideSetup, needsSetup, setupStep } from './setup'

const model: ModelView = {
  label: 'zai',
  base_url: 'https://x',
  model: 'glm',
  key_set: true,
  key_file: null,
  temperature: 0.2,
  max_tokens: 4096,
  context_window: null,
  prices: null,
}

describe('needsSetup', () => {
  it('is true with no model, true with a model but no Assistant model of this user, false otherwise', () => {
    expect(needsSetup([], null)).toBe(true)
    expect(needsSetup([model], null)).toBe(true)
    expect(needsSetup([model], 'zai')).toBe(false)
  })
})

describe('decideSetup', () => {
  it('waits until the models and the user settings are loaded, then latches on what it finds', () => {
    expect(decideSetup('pending', false, [], null)).toBe('pending')
    expect(decideSetup('pending', true, [], null)).toBe('active')
    expect(decideSetup('pending', true, [model], 'zai')).toBe('done')
  })

  it('stays active once step 2 has made setup unnecessary (BUG-029)', () => {
    expect(decideSetup('active', true, [model], 'zai')).toBe('active')
  })

  it('never re-opens once the user has left it', () => {
    expect(decideSetup('done', true, [], null)).toBe('done')
  })
})

describe('setupStep', () => {
  it('walks add a model → choose the Assistant model → create a project', () => {
    expect(setupStep([], null)).toBe('model')
    expect(setupStep([model], null)).toBe('assistant')
    expect(setupStep([model], 'zai')).toBe('project')
  })

  it('a user who signs in when a model exists starts at step 2 (SPEC §14)', () => {
    expect(setupStep([model], null)).toBe('assistant')
  })
})
```

`frontend/src/api/client.test.ts` — add at the end:

```ts
function recordFetch(body: unknown, status = 200) {
  const fetchMock = vi.fn(
    async (_input: RequestInfo | URL, _init?: RequestInit) =>
      new Response(status === 204 ? null : JSON.stringify(body), {
        status,
        headers: { 'Content-Type': 'application/json' },
      }),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

it('PATCHes the user settings with only the fields given', async () => {
  const fetchMock = recordFetch({})
  await api.patchMySettings({ assistant_model: null })
  expect(fetchMock).toHaveBeenCalledWith(
    '/api/me/settings',
    expect.objectContaining({ method: 'PATCH', body: '{"assistant_model":null}' }),
  )
})

it('pins and unpins under /api/me/pins, with the project id encoded', async () => {
  const fetchMock = recordFetch({})
  await api.pinProject('my project')
  await api.unpinProject('my project')
  expect(fetchMock.mock.calls.map((call) => [call[0], call[1]?.method])).toEqual([
    ['/api/me/pins/my%20project', 'PUT'],
    ['/api/me/pins/my%20project', 'DELETE'],
  ])
})

it('reads, writes and deletes the layout of a project under /api/me/layouts', async () => {
  const get = recordFetch({ layout: null })
  expect(await api.getLayout('demo')).toEqual({ layout: null })
  expect(get.mock.calls[0][0]).toBe('/api/me/layouts/demo')

  const put = recordFetch(null, 204)
  await api.putLayout('demo', { dockview: { grid: {} }, palette: 'collapsed' })
  expect(put.mock.calls[0][0]).toBe('/api/me/layouts/demo')
  expect(put.mock.calls[0][1]).toMatchObject({ method: 'PUT', body: '{"dockview":{"grid":{}},"palette":"collapsed"}' })

  const del = recordFetch(null, 204)
  await api.deleteLayout('demo')
  expect(del.mock.calls[0][0]).toBe('/api/me/layouts/demo')
  expect(del.mock.calls[0][1]).toMatchObject({ method: 'DELETE' })
})

it('reads and writes the user app-wide memory under /api/me/memory', async () => {
  const fetchMock = recordFetch({ text: '- a fact' })
  await api.putMyMemory('- a fact')
  expect(fetchMock).toHaveBeenCalledWith(
    '/api/me/memory',
    expect.objectContaining({ method: 'PUT', body: '{"text":"- a fact"}' }),
  )
})
```

`frontend/src/App.test.tsx` — after `const settings: AppSettings = { … }` add:

```ts
const user: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  assistant_model: 'zai',
  pins: [],
}
```

add `import type { UserSettings } from './api/userTypes'`, add `vi.spyOn(api, 'getMySettings').mockResolvedValue(user)` to `mockAppLoad()`, and replace each `{ name: '← Back' }` (two tests) with `{ name: 'Close settings' }`.

`frontend/src/assistant/AssistantPanel.test.tsx` — replace lines 6 and 8 with `import type { UserSettings } from '../api/userTypes'` and `import { useUserStore } from '../store/userStore'`; replace the `const settings: AppSettings = { … }` block (lines 15-30) with:

```ts
const user: UserSettings = {
  version: 1,
  appearance: { theme: 'auto', accent: 'blue', text_size: 'default' },
  assistant_model: 'zai',
  pins: [],
}
```

and line 64 with `useUserStore.setState({ settings: user })`.

- [ ] **Step 3: Run to see them fail**

Run: `cd frontend && npx vitest run src/store/userStore.test.ts src/settings src/setup src/api/client.test.ts src/assistant/AssistantPanel.test.tsx src/App.test.tsx`
Expected: FAIL — `Cannot find module './userStore'`, `'./AppearanceSection'`, `'./SettingsSheet'`; `api.patchMySettings is not a function`; `needsSetup` gets a string where it reads `.assistant_model`; the price fields are not found; App.test finds no "Close settings" button.

- [ ] **Step 4: Implement the API layer and the user store**

`frontend/src/api/userTypes.ts` (new):

```ts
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
```

`frontend/src/api/runTypes.ts` — after `export type ModelPayload = …` add:

```ts
/** USD per million tokens (R3). The cost is calculated where it shows
 *  (`money.ts`), never stored; a model with no prices shows `—`. */
export type Prices = Wire<components['schemas']['Prices']>
```

`frontend/src/api/client.ts` — extend the imports:

```ts
import type { LayoutView, ProjectLayout, UserSettings, UserSettingsPatch } from './userTypes'
```

replace lines 180-185 (`getMemory`, `saveMemory` and their comment) with nothing, and add at the end of the `api` object, after `pinOutput`:

```ts

  // The signed-in user's own settings (Phase 9, R1): kept in
  // `config/users/<author id>/` on the server, never in a project and never
  // in history. The author id is `local` until Phase 10.
  getMySettings: () => request<UserSettings>('/api/me/settings'),
  patchMySettings: (patch: UserSettingsPatch) =>
    request<UserSettings>('/api/me/settings', { method: 'PATCH', body: JSON.stringify(patch) }),
  pinProject: (project: string) => request<UserSettings>(`/api/me/pins/${seg(project)}`, { method: 'PUT' }),
  unpinProject: (project: string) => request<UserSettings>(`/api/me/pins/${seg(project)}`, { method: 'DELETE' }),
  getLayout: (project: string) => request<LayoutView>(`/api/me/layouts/${seg(project)}`),
  putLayout: (project: string, layout: ProjectLayout) =>
    request<void>(`/api/me/layouts/${seg(project)}`, { method: 'PUT', body: JSON.stringify(layout) }),
  deleteLayout: (project: string) => request<void>(`/api/me/layouts/${seg(project)}`, { method: 'DELETE' }),
  // The user's app-wide Assistant memory: one Markdown file in the user's
  // config folder, not undoable. A project's own memory is an ordinary
  // project file (`assistant/memory.md`), read and written with readFile/writeFile.
  getMyMemory: () => request<MemoryText>('/api/me/memory'),
  putMyMemory: (text: string) =>
    request<MemoryText>('/api/me/memory', { method: 'PUT', body: JSON.stringify({ text }) }),
```

`frontend/src/store/userStore.ts` (new):

```ts
import { create } from 'zustand'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { UserSettings, UserSettingsPatch } from '../api/userTypes'
import { applyAppearance } from '../design/appearance'
import { useToastStore } from './toastStore'

/**
 * The signed-in user's settings (Phase 9, R1): appearance, the Assistant's
 * model, pins. The server is authoritative; this holds its last answer. One
 * exception, for the eyes: a new appearance applies at once, before the
 * server answers, and goes back with a toast when the server refuses it.
 */
interface UserState {
  settings: UserSettings | null
  load: () => Promise<void>
  patch: (p: UserSettingsPatch) => Promise<void>
  pin: (project: string) => Promise<void>
  unpin: (project: string) => Promise<void>
}

const fail = (failure: unknown) => useToastStore.getState().push({ kind: 'error', message: errorMessage(failure) })

export const useUserStore = create<UserState>((set, get) => ({
  settings: null,

  load: async () => {
    try {
      const settings = await api.getMySettings()
      set({ settings })
      applyAppearance(settings.appearance)
    } catch (failure) {
      fail(failure)
    }
  },

  patch: async (p) => {
    const before = get().settings
    if (p.appearance && before) {
      applyAppearance(p.appearance)
      set({ settings: { ...before, appearance: p.appearance } })
    }
    try {
      const settings = await api.patchMySettings(p)
      set({ settings })
      applyAppearance(settings.appearance)
    } catch (failure) {
      if (before) {
        set({ settings: before })
        applyAppearance(before.appearance)
      }
      fail(failure)
    }
  },

  pin: async (project) => {
    try {
      set({ settings: await api.pinProject(project) })
    } catch (failure) {
      fail(failure)
    }
  },

  unpin: async (project) => {
    try {
      set({ settings: await api.unpinProject(project) })
    } catch (failure) {
      fail(failure)
    }
  },
}))
```

`frontend/src/assistant/MemoryDrawer.tsx` — replace lines 86-112 (`AppMemoryEditor` with its comment):

```tsx
/**
 * The app-wide half: the signed-in user's own memory file, in their config
 * folder on the server (R1), never in a project. No history entry records it,
 * so it is not undoable. Reused by Settings → Assistant.
 */
export function AppMemoryEditor() {
  const pushToast = useToastStore((s) => s.push)
  const load = useCallback(() => api.getMyMemory().then((res) => res.text), [])
  const onError = useCallback(
    (failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }),
    [pushToast],
  )
  const { state, retry, set } = useLoad(load, { onError })

  const save = (draft: string) => api.putMyMemory(draft).then((res) => set(res.text))

  if (state.status === 'failed') return <LoadFailed what="your app-wide memory" onRetry={retry} />

  return (
    <div className="memory-scope">
      <p className="memory-hint">All your projects. Not undoable. Kept in your user settings, never in a project.</p>
      <MemoryEditor initial={state.status === 'ready' ? state.value : null} placeholder={NOTHING_YET} onSave={save} />
    </div>
  )
}
```

`frontend/src/assistant/AssistantPanel.tsx` — line 5 becomes `import { useUserStore } from '../store/userStore'`; line 30 (`const settings = useAppStore((s) => s.settings)`) becomes:

```ts
  const modelConfigured = useUserStore((s) => s.settings?.assistant_model != null)
```

and line 37 (`const modelConfigured = settings?.assistant_model != null`) is deleted.

- [ ] **Step 5: Implement the model form prices**

`frontend/src/settings/modelForm.ts` — add to the `ModelDraft` interface after `contextWindow`:

```ts
  /** The three prices as typed, USD per million tokens (R3). All blank: no
   *  prices; the cost then shows `—`. A blank cached price uses the input price. */
  priceInput: string
  priceCached: string
  priceOutput: string
```

add `priceInput: '', priceCached: '', priceOutput: ''` to `EMPTY_DRAFT`, and in `draftFromView` after `contextWindow`:

```ts
    priceInput: view.prices ? String(view.prices.input) : '',
    priceCached: view.prices?.cached_input == null ? '' : String(view.prices.cached_input),
    priceOutput: view.prices ? String(view.prices.output) : '',
```

In `toModelPayload`, before `return payload`:

```ts
  // The prices, by the same PATCH rule as the context window: absent keeps,
  // null clears. All three blank on an edit is a clear.
  const prices = pricesOf(draft)
  if (prices) payload.prices = prices
  else if (mode === 'edit') payload.prices = null
```

In `draftProblem`, before `return null`:

```ts
  const typed = [draft.priceInput, draft.priceCached, draft.priceOutput].map(parsePrice)
  if (typed.some((price) => Number.isNaN(price))) return 'A price must be a number, 0 or more, or blank.'
  const [input, cached, output] = typed
  if ((input === null) !== (output === null) || (cached !== null && input === null)) {
    return 'Give the input and the output price, or leave all three prices blank.'
  }
```

and add at the end of the file:

```ts
/** A typed price: null when blank, NaN when it is not a number of 0 or more. */
function parsePrice(text: string): number | null {
  const trimmed = text.trim()
  if (trimmed === '') return null
  const value = Number(trimmed)
  return Number.isFinite(value) && value >= 0 ? value : Number.NaN
}

/** The prices to send, or null when all three fields are blank. Call it only
 *  on a draft `draftProblem` accepts. */
function pricesOf(draft: ModelDraft): NonNullable<ModelPayload['prices']> | null {
  const input = parsePrice(draft.priceInput)
  const output = parsePrice(draft.priceOutput)
  if (input === null || output === null) return null
  return { input, cached_input: parsePrice(draft.priceCached), output }
}

/** The host of a base URL (`api.z.ai`): where a model is served (R20). The
 *  text itself when it is not a URL. */
export function hostOf(baseUrl: string): string {
  try {
    return new URL(baseUrl).host
  } catch {
    return baseUrl
  }
}
```

`frontend/src/settings/ModelForm.tsx` — after the Context window `<label>` (line 245) add:

```tsx
      <fieldset className="settings-keys">
        <legend>Prices (optional)</legend>
        <div className="model-form-row">
          <label className="settings-field">
            <span>Input price</span>
            <input inputMode="decimal" value={draft.priceInput} onChange={(event) => set({ priceInput: event.target.value })} placeholder="none" />
          </label>
          <label className="settings-field">
            <span>Cached input price</span>
            <input inputMode="decimal" value={draft.priceCached} onChange={(event) => set({ priceCached: event.target.value })} placeholder="the input price" />
          </label>
          <label className="settings-field">
            <span>Output price</span>
            <input inputMode="decimal" value={draft.priceOutput} onChange={(event) => set({ priceOutput: event.target.value })} placeholder="none" />
          </label>
        </div>
        <p className="settings-hint">
          USD per million tokens. Wocai uses them only to show costs; a budget stays in tokens. With no
          prices, a cost shows as —.
        </p>
      </fieldset>
```

- [ ] **Step 6: Implement the Settings sheet and its sections**

`frontend/src/design/SegmentedControl.tsx` (new):

```tsx
import { useRef, type KeyboardEvent } from 'react'

/** The index an arrow key moves a radio group to (SegmentedControl.md:
 *  the arrow keys move the choice, Home and End go to the ends), wrapping at
 *  both ends; null for any other key. */
export function nextIndex(key: string, index: number, length: number): number | null {
  switch (key) {
    case 'ArrowRight':
    case 'ArrowDown':
      return (index + 1) % length
    case 'ArrowLeft':
    case 'ArrowUp':
      return (index - 1 + length) % length
    case 'Home':
      return 0
    case 'End':
      return length - 1
    default:
      return null
  }
}

export interface SegmentOption<T extends string> {
  value: T
  label: string
}

/**
 * Two to five exclusive choices on a surface-3 track (SegmentedControl.md):
 * a radio group, one Tab stop; the arrow keys move the choice and the focus
 * together.
 */
export function SegmentedControl<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string
  options: readonly SegmentOption<T>[]
  value: T
  onChange: (value: T) => void
}) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([])
  const current = Math.max(0, options.findIndex((option) => option.value === value))

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const next = nextIndex(event.key, current, options.length)
    if (next === null) return
    event.preventDefault()
    onChange(options[next].value)
    buttons.current[next]?.focus()
  }

  return (
    <div className="wc-seg" role="radiogroup" aria-label={label} onKeyDown={onKeyDown}>
      {options.map((option, index) => (
        <button
          key={option.value}
          ref={(element) => {
            buttons.current[index] = element
          }}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          tabIndex={index === current ? 0 : -1}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}
```

`frontend/src/settings/AppearanceSection.tsx` (new):

```tsx
import { useRef, type KeyboardEvent } from 'react'

import {
  ACCENTS,
  DEFAULT_APPEARANCE,
  TEXT_SIZES,
  type Accent,
  type Appearance,
  type TextSize,
  type Theme,
} from '../design/appearance'
import { SegmentedControl, nextIndex } from '../design/SegmentedControl'
import { useUserStore } from '../store/userStore'

const THEME_OPTIONS: readonly { value: Theme; label: string }[] = [
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
  { value: 'auto', label: 'Automatic' },
]

const ACCENT_LABELS: Readonly<Record<Accent, string>> = {
  blue: 'Blue',
  purple: 'Purple',
  pink: 'Pink',
  orange: 'Orange',
  green: 'Green',
  graphite: 'Graphite',
}

const TEXT_SIZE_LABELS: Readonly<Record<TextSize, string>> = {
  small: 'Small',
  default: 'Default',
  large: 'Large',
  larger: 'Larger',
}

const TEXT_SIZE_OPTIONS = TEXT_SIZES.map((value) => ({ value, label: TEXT_SIZE_LABELS[value] }))

/**
 * Settings → Appearance (AppearanceSettings.md): the theme, six accent
 * swatches and four text sizes. A change applies at once; there is no Save
 * button. The values are the user's settings on the server.
 */
export function AppearanceSection() {
  const appearance = useUserStore((s) => s.settings?.appearance ?? DEFAULT_APPEARANCE)
  const patch = useUserStore((s) => s.patch)
  const swatches = useRef<(HTMLButtonElement | null)[]>([])
  const accentIndex = Math.max(0, ACCENTS.indexOf(appearance.accent))

  const change = (next: Partial<Appearance>) => {
    void patch({ appearance: { ...appearance, ...next } })
  }

  const onSwatchKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const next = nextIndex(event.key, accentIndex, ACCENTS.length)
    if (next === null) return
    event.preventDefault()
    change({ accent: ACCENTS[next] })
    swatches.current[next]?.focus()
  }

  return (
    <>
      <div className="form-group">
        <div className="form-row">
          <span className="form-label">Appearance</span>
          <SegmentedControl
            label="Appearance"
            options={THEME_OPTIONS}
            value={appearance.theme}
            onChange={(theme) => change({ theme })}
          />
        </div>
        <div className="form-row">
          <span className="form-label" id="appearance-accent">
            Accent color
          </span>
          <div className="swatches" role="radiogroup" aria-labelledby="appearance-accent" onKeyDown={onSwatchKey}>
            {ACCENTS.map((accent, index) => (
              <button
                key={accent}
                ref={(element) => {
                  swatches.current[index] = element
                }}
                type="button"
                role="radio"
                className={`swatch swatch-${accent}`}
                aria-checked={accent === appearance.accent}
                aria-label={ACCENT_LABELS[accent]}
                title={ACCENT_LABELS[accent]}
                tabIndex={index === accentIndex ? 0 : -1}
                onClick={() => change({ accent })}
              />
            ))}
          </div>
        </div>
        <div className="form-row">
          <span className="form-label">Text size</span>
          <SegmentedControl
            label="Text size"
            options={TEXT_SIZE_OPTIONS}
            value={appearance.text_size}
            onChange={(text_size) => change({ text_size })}
          />
        </div>
      </div>
      <p className="form-note">
        A change applies at once. Wocai keeps these settings for you on the server, so they also apply in
        a different browser.
      </p>
    </>
  )
}
```

`frontend/src/settings/sharedSettings.ts` (new):

```ts
import { useEffect, useState } from 'react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { AppSettings } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { maskingDraftFrom, maskingProblem, toMasking, type MaskingDraft } from './masking'

/** The shared settings as the three sections edit them: one draft of
 *  `config/app.json`, the Masking block as strings (`masking.ts`). */
export interface SharedSettings {
  draft: AppSettings | null
  setDraft: (next: AppSettings) => void
  masking: MaskingDraft | null
  setMasking: (next: MaskingDraft) => void
  /** Why the Masking block cannot be saved, or null. */
  problem: string | null
  dirty: boolean
  save: () => Promise<void>
}

/**
 * The shared settings (Run defaults, Masking, History caps — one document
 * for every user, R18), loaded once when the sheet opens and edited as one
 * draft, so a change in one section survives a visit to another. The PUT
 * replaces the whole document; the copies after a save come from the
 * server's answer, which is authoritative.
 */
export function useSharedSettings(): SharedSettings {
  const [saved, setSaved] = useState<AppSettings | null>(null)
  const [draft, setDraft] = useState<AppSettings | null>(null)
  const [masking, setMasking] = useState<MaskingDraft | null>(null)
  const pushToast = useToastStore((s) => s.push)

  useEffect(() => {
    api.getAppSettings().then(
      (settings) => {
        setSaved(settings)
        setDraft(settings)
        setMasking(maskingDraftFrom(settings.defaults.masking))
      },
      (failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }),
    )
  }, [pushToast])

  const problem = masking ? maskingProblem(masking) : null
  const toSave =
    draft && masking && problem === null
      ? { ...draft, defaults: { ...draft.defaults, masking: toMasking(masking) } }
      : draft
  const dirty =
    saved !== null && toSave !== null && (problem !== null || JSON.stringify(saved) !== JSON.stringify(toSave))

  const save = async () => {
    if (!toSave || problem !== null) return
    try {
      const result = await api.saveAppSettings(toSave)
      setSaved(result)
      setDraft(result)
      setMasking(maskingDraftFrom(result.defaults.masking))
      useAppStore.getState().setSettings(result)
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  return { draft, setDraft, masking, setMasking, problem, dirty, save }
}
```

`frontend/src/settings/SharedSections.tsx` (new):

```tsx
import type { AppSettings } from '../api/runTypes'
import { TRIGGER_MAX } from './masking'
import type { SharedSettings } from './sharedSettings'

const SHARED_NOTE = 'These settings are shared: they apply to every user and every project.'

// The two loop rails are optional: a blank field is null, "no limit". The
// script caps always hold a number.
type RailKey =
  | 'stage_token_budget'
  | 'max_iterations'
  | 'script_timeout_s'
  | 'script_memory_cap_mb'
  | 'script_output_cap_bytes'

const RUN_FIELDS: readonly { key: RailKey; label: string; hint: string; optional?: boolean }[] = [
  {
    key: 'stage_token_budget',
    label: 'Stage token budget',
    hint: 'The prompt and completion tokens one stage can use before the run stops. Blank: no limit.',
    optional: true,
  },
  {
    key: 'max_iterations',
    label: 'Max loop iterations',
    hint: 'The model calls one stage can make before the run stops. Blank: no limit.',
    optional: true,
  },
  { key: 'script_timeout_s', label: 'Script timeout (s)', hint: 'For each script run.' },
  { key: 'script_memory_cap_mb', label: 'Script memory cap (MB)', hint: 'For each script run.' },
  {
    key: 'script_output_cap_bytes',
    label: 'Script output cap (bytes)',
    hint: 'How much stdout and stderr goes back to the loop.',
  },
]

type HistoryKey = 'history_max_entries' | 'history_max_bytes' | 'history_blob_cap_bytes' | 'history_mirror_cap_bytes'

const HISTORY_FIELDS: readonly { key: HistoryKey; label: string; hint: string }[] = [
  { key: 'history_max_entries', label: 'Max entries', hint: 'The entries a project keeps. The oldest go first.' },
  { key: 'history_max_bytes', label: 'Max content (bytes)', hint: 'The file contents the history of a project keeps, in total.' },
  {
    key: 'history_blob_cap_bytes',
    label: 'Per-file capture cap (bytes)',
    hint: 'A larger file is recorded without its content: you cannot undo its change.',
  },
  {
    key: 'history_mirror_cap_bytes',
    label: 'Per-file watcher cap (bytes)',
    hint: 'The file watcher keeps no copy of a larger file.',
  },
]

function SaveBar({ shared }: { shared: SharedSettings }) {
  return (
    <div className="form-actions">
      {shared.dirty && <span className="form-note">Not saved</span>}
      <button
        type="button"
        className="wc-btn primary"
        disabled={!shared.dirty || shared.problem !== null}
        onClick={() => void shared.save()}
      >
        Save shared settings
      </button>
    </div>
  )
}

function Loading() {
  return <p className="form-note">Loading…</p>
}

export function RunDefaultsSection({ shared }: { shared: SharedSettings }) {
  const { draft, setDraft } = shared
  if (!draft) return <Loading />
  const setField = (key: RailKey, raw: string, optional: boolean) =>
    setDraft({
      ...draft,
      defaults: { ...draft.defaults, [key]: optional && raw.trim() === '' ? null : Number(raw) },
    } as AppSettings)
  return (
    <>
      <p className="form-note">{SHARED_NOTE}</p>
      <div className="form-group">
        {RUN_FIELDS.map((field) => (
          <label className="form-row" key={field.key}>
            <span className="form-label">
              {field.label}
              <small className="form-help">{field.hint}</small>
            </span>
            <input
              type="number"
              min={1}
              value={draft.defaults[field.key] ?? ''}
              placeholder={field.optional ? 'No limit' : undefined}
              onChange={(event) => setField(field.key, event.target.value, field.optional ?? false)}
            />
          </label>
        ))}
      </div>
      <SaveBar shared={shared} />
    </>
  )
}

export function MaskingSection({ shared }: { shared: SharedSettings }) {
  const { masking, setMasking, problem } = shared
  if (!masking) return <Loading />
  return (
    <>
      <p className="form-note">
        In a long stage or Assistant turn, old tool results fill the context. Masking replaces the old ones
        with a short note in the request to the model. The stored messages do not change. {SHARED_NOTE}
      </p>
      <div className="form-group">
        <label className="form-row">
          <span className="form-label">Clear old tool results</span>
          <input
            type="checkbox"
            checked={masking.enabled}
            onChange={(event) => setMasking({ ...masking, enabled: event.target.checked })}
          />
        </label>
        <label className="form-row">
          <span className="form-label">
            Clear when the context is this full
            <small className="form-help">
              A share of the model's context window, above 0 and at most {TRIGGER_MAX}. A model with no
              context window set clears at 100,000 tokens.
            </small>
          </span>
          <input
            type="number"
            step="any"
            min={0}
            max={TRIGGER_MAX}
            value={masking.triggerRatio}
            onChange={(event) => setMasking({ ...masking, triggerRatio: event.target.value })}
          />
        </label>
        <label className="form-row">
          <span className="form-label">
            Keep the last N results
            <small className="form-help">The newest tool results always stay in full.</small>
          </span>
          <input
            type="number"
            min={1}
            step={1}
            value={masking.keepRecent}
            onChange={(event) => setMasking({ ...masking, keepRecent: event.target.value })}
          />
        </label>
        <label className="form-row">
          <span className="form-label">
            Clear only when at least this many tokens can go
            <small className="form-help">
              Each clearing changes the start of the context, so the provider's cache must fill again. A
              small clearing can cost more than it saves.
            </small>
          </span>
          <input
            type="number"
            min={0}
            step={1}
            value={masking.minClearTokens}
            onChange={(event) => setMasking({ ...masking, minClearTokens: event.target.value })}
          />
        </label>
      </div>
      {problem && <p className="form-problem">{problem}</p>}
      <SaveBar shared={shared} />
    </>
  )
}

export function HistorySection({ shared }: { shared: SharedSettings }) {
  const { draft, setDraft } = shared
  if (!draft) return <Loading />
  return (
    <>
      <p className="form-note">
        History is kept by the app and has caps; it is not version control. Put the project folder in git to
        keep its versions. {SHARED_NOTE}
      </p>
      <div className="form-group">
        {HISTORY_FIELDS.map((field) => (
          <label className="form-row" key={field.key}>
            <span className="form-label">
              {field.label}
              <small className="form-help">{field.hint}</small>
            </span>
            <input
              type="number"
              min={1}
              step={1}
              value={draft.defaults[field.key]}
              onChange={(event) =>
                setDraft({ ...draft, defaults: { ...draft.defaults, [field.key]: Number(event.target.value) } })
              }
            />
          </label>
        ))}
      </div>
      <SaveBar shared={shared} />
    </>
  )
}
```

`frontend/src/settings/ModelsSection.tsx` (new; the model part of the deleted `Settings.tsx`):

```tsx
import { useEffect, useState } from 'react'

import { ApiError, api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ModelPayload, ModelView, Prices } from '../api/runTypes'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { useUserStore } from '../store/userStore'
// Explicit extension: `ModelForm.tsx` (the component) and `modelForm.ts` (the
// pure logic) differ only in casing; extensionless resolution tries `.ts`
// first, so on a case-insensitive filesystem `./ModelForm` would resolve to
// the logic module.
import { ModelForm } from './ModelForm.tsx'
import { hostOf } from './modelForm'

const NEW_MODEL = '\u0000new'

/** A delete the server refused with 409 `model_in_use`, waiting for a replacement. */
interface InUse {
  label: string
  /** The server's sentence: why it refused the delete. */
  message: string
  /** The server's list: the agents, and the users whose Assistant model it is. */
  detail: string
  replacement: string
}

function keyState(model: ModelView): string {
  if (model.key_file) return `key file: ${model.key_file}`
  return model.key_set ? 'key stored' : 'no key'
}

function pricesLine(prices: Prices | null): string {
  if (!prices) return 'No prices: costs show as —.'
  const cached = prices.cached_input ?? prices.input
  return `USD per million tokens: input ${prices.input}, cached input ${cached}, output ${prices.output}`
}

/** Settings → Models (SPEC §8): the entries, Test connection, Edit, Delete
 *  with a replacement when the model is in use, and Add a model. */
export function ModelsSection() {
  const models = useAppStore((s) => s.models)
  const reloadModels = useAppStore((s) => s.reloadModels)
  const pushToast = useToastStore((s) => s.push)
  const [editing, setEditing] = useState<string | null>(null)
  const [tests, setTests] = useState<Record<string, string>>({})
  const [inUse, setInUse] = useState<InUse | null>(null)

  useEffect(() => {
    reloadModels().catch((failure: unknown) => pushToast({ kind: 'error', message: errorMessage(failure) }))
  }, [reloadModels, pushToast])

  const submitModel = async (payload: ModelPayload) => {
    try {
      if (editing === NEW_MODEL) await api.createModel(payload)
      else if (editing) await api.updateModel(editing, payload)
      setEditing(null)
      await reloadModels()
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  const test = async (label: string) => {
    setTests((current) => ({ ...current, [label]: 'Testing…' }))
    try {
      const result = await api.testModel(label)
      setTests((current) => ({
        ...current,
        [label]: `OK: ${result.latency_ms} ms · ${result.model} · replied “${result.sample}”`,
      }))
    } catch (failure) {
      // The server's message as it is: an auth failure or a wrong base URL is
      // why this button exists (SPEC §12).
      setTests((current) => ({ ...current, [label]: errorMessage(failure) }))
    }
  }

  const remove = async (label: string, replacement?: string) => {
    try {
      await api.deleteModel(label, replacement)
      setInUse(null)
      await reloadModels()
      // A replacement may have changed this user's Assistant model too.
      if (replacement) await useUserStore.getState().load()
    } catch (failure) {
      if (failure instanceof ApiError && failure.code === 'model_in_use') {
        setInUse({ label, message: failure.message, detail: failure.detail ?? '', replacement: '' })
        return
      }
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  return (
    <>
      <p className="form-note">
        Wocai keeps the keys in its config folder, never in a project, and never sends a key to this screen.
        A project folder that you copy to a different computer holds no secret.
      </p>
      {models.length === 0 ? (
        <p className="settings-empty">No model is configured.</p>
      ) : (
        <ul className="form-group model-list">
          {models.map((model) => (
            <li key={model.label} className="model-row">
              <div className="model-row-main">
                <span className="model-row-label">{model.label}</span>
                <span className="model-row-detail">
                  {model.model} · {hostOf(model.base_url)} · {keyState(model)}
                </span>
                <span className="model-row-detail">{pricesLine(model.prices)}</span>
              </div>
              <div className="model-row-actions">
                <button type="button" className="wc-btn" onClick={() => void test(model.label)}>
                  Test connection
                </button>
                <button type="button" className="wc-btn" onClick={() => setEditing(model.label)}>
                  Edit
                </button>
                <button type="button" className="wc-btn danger" onClick={() => void remove(model.label)}>
                  Delete
                </button>
              </div>
              {tests[model.label] && (
                <div className="test-result" aria-live="polite">
                  {tests[model.label]}
                </div>
              )}
              {editing === model.label && (
                <ModelForm mode="edit" initial={model} onSubmit={submitModel} onCancel={() => setEditing(null)} />
              )}
              {inUse?.label === model.label && (
                <div className="settings-inuse" role="alert">
                  <p>{inUse.message}</p>
                  {inUse.detail && <p className="settings-inuse-who">Used by: {inUse.detail}</p>}
                  <label className="settings-field">
                    <span>Use this model instead</span>
                    <select
                      value={inUse.replacement}
                      onChange={(event) => setInUse({ ...inUse, replacement: event.target.value })}
                    >
                      <option value="">Choose a replacement…</option>
                      {models
                        .filter((candidate) => candidate.label !== inUse.label)
                        .map((candidate) => (
                          <option key={candidate.label} value={candidate.label}>
                            {candidate.label}
                          </option>
                        ))}
                    </select>
                  </label>
                  <div className="model-form-actions">
                    <button
                      type="button"
                      className="wc-btn danger"
                      disabled={!inUse.replacement}
                      onClick={() => void remove(inUse.label, inUse.replacement)}
                    >
                      Replace and delete
                    </button>
                    <button type="button" className="wc-btn" onClick={() => setInUse(null)}>
                      Keep the model
                    </button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {editing === NEW_MODEL ? (
        <div className="form-group model-new">
          <ModelForm mode="create" initial={null} onSubmit={submitModel} onCancel={() => setEditing(null)} />
        </div>
      ) : (
        <div className="form-actions">
          <button type="button" className="wc-btn primary lg" onClick={() => setEditing(NEW_MODEL)}>
            Add a model
          </button>
        </div>
      )}
    </>
  )
}
```

`frontend/src/settings/AssistantSection.tsx` (new):

```tsx
import { AppMemoryEditor } from '../assistant/MemoryDrawer'
import { useAppStore } from '../store/appStore'
import { useUserStore } from '../store/userStore'

/** Settings → Assistant: this user's Assistant model (R2) and their app-wide
 *  memory (R1). Both are the user's own settings, not shared. */
export function AssistantSection({ onManageModels }: { onManageModels: () => void }) {
  const models = useAppStore((s) => s.models)
  const assistantModel = useUserStore((s) => s.settings?.assistant_model ?? null)
  const patch = useUserStore((s) => s.patch)

  return (
    <>
      <h2 className="form-group-title">Model</h2>
      <div className="form-group">
        <label className="form-row">
          <span className="form-label">
            Assistant model
            <small className="form-help">Each user chooses the model of their Assistant.</small>
          </span>
          <select
            value={assistantModel ?? ''}
            onChange={(event) => void patch({ assistant_model: event.target.value || null })}
          >
            <option value="">Not chosen</option>
            {models.map((model) => (
              <option key={model.label} value={model.label}>
                {model.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {assistantModel === null && (
        <p className="form-note">Choose a model. Until you do, the Assistant cannot start a turn.</p>
      )}
      <div className="form-actions">
        <button type="button" className="link" onClick={onManageModels}>
          Manage models…
        </button>
      </div>

      <h2 className="form-group-title">App-wide memory</h2>
      <p className="form-note">
        Facts that the Assistant keeps for you in all your projects: preferences, corrections, what worked.
        Plain Markdown, one dated bullet for each fact; you can edit it. Wocai refuses a text that holds a
        configured API key. The memory of one project is in its Assistant panel, under Memory.
      </p>
      <AppMemoryEditor />
    </>
  )
}
```

`frontend/src/settings/SettingsSheet.tsx` (new):

```tsx
import { useState, type KeyboardEvent } from 'react'
import { Cpu, EyeOff, Gauge, History as HistoryIcon, Palette, Sparkles, X, type LucideIcon } from 'lucide-react'

import { AppearanceSection } from './AppearanceSection'
import { AssistantSection } from './AssistantSection'
import { ModelsSection } from './ModelsSection'
import { HistorySection, MaskingSection, RunDefaultsSection } from './SharedSections'
import { useSharedSettings } from './sharedSettings'

export type SectionId = 'appearance' | 'models' | 'assistant' | 'run-defaults' | 'masking' | 'history'

const SECTIONS: readonly { id: SectionId; label: string; icon: LucideIcon }[] = [
  { id: 'appearance', label: 'Appearance', icon: Palette },
  { id: 'models', label: 'Models', icon: Cpu },
  { id: 'assistant', label: 'Assistant', icon: Sparkles },
  { id: 'run-defaults', label: 'Run defaults', icon: Gauge },
  { id: 'masking', label: 'Masking', icon: EyeOff },
  { id: 'history', label: 'History', icon: HistoryIcon },
]

/**
 * Settings as a sheet (SPEC §4, SettingsSheet.md): a sidebar of sections and
 * the chosen section as grouped rows. Appearance, the Assistant model and the
 * app-wide memory are the user's own; Models, Run defaults, Masking and
 * History are shared by every user. The bottom of the sidebar is the slot for
 * the signed-in user and Sign out (Phase 10, R24): empty in Phase 9. Close
 * with the close button or Escape.
 */
export function SettingsSheet({
  initialSection = 'appearance',
  onClose,
}: {
  initialSection?: SectionId
  onClose: () => void
}) {
  const [section, setSection] = useState<SectionId>(initialSection)
  // One draft of the shared document for the three shared sections, kept
  // while the user moves between sections.
  const shared = useSharedSettings()
  const current = SECTIONS.find((candidate) => candidate.id === section) ?? SECTIONS[0]

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'Escape' || event.defaultPrevented) return
    event.preventDefault()
    onClose()
  }

  return (
    <div className="settings-sheet" onKeyDown={onKeyDown}>
      <nav className="settings-sidebar" aria-label="Settings sections">
        <ul className="settings-nav">
          {SECTIONS.map(({ id, label, icon: Icon }) => (
            <li key={id}>
              <button
                type="button"
                className="settings-nav-item"
                aria-current={id === section ? 'true' : undefined}
                onClick={() => setSection(id)}
              >
                <Icon aria-hidden="true" />
                {label}
              </button>
            </li>
          ))}
        </ul>
        <div className="settings-sidebar-foot" data-slot="account" />
      </nav>
      <section className="settings-main" aria-labelledby="settings-heading">
        <header className="settings-main-head">
          <h1 id="settings-heading">{current.label}</h1>
          <button
            type="button"
            className="wc-icon-btn"
            aria-label="Close settings"
            title="Close settings (Esc)"
            onClick={onClose}
          >
            <X aria-hidden="true" />
          </button>
        </header>
        {section === 'appearance' && <AppearanceSection />}
        {section === 'models' && <ModelsSection />}
        {section === 'assistant' && <AssistantSection onManageModels={() => setSection('models')} />}
        {section === 'run-defaults' && <RunDefaultsSection shared={shared} />}
        {section === 'masking' && <MaskingSection shared={shared} />}
        {section === 'history' && <HistorySection shared={shared} />}
      </section>
    </div>
  )
}
```

Delete the old screen: `git rm frontend/src/settings/Settings.tsx frontend/src/settings/Settings.test.tsx`.

- [ ] **Step 7: Implement Setup and App on the user settings**

`frontend/src/setup/setup.ts` (replace the whole file):

```ts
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
 *  required steps. A user who signs in when a model exists only chooses
 *  their Assistant model. */
export function needsSetup(models: ModelView[], assistantModel: string | null): boolean {
  return models.length === 0 || assistantModel === null
}

export function setupStep(models: ModelView[], assistantModel: string | null): SetupStep {
  if (models.length === 0) return 'model'
  if (assistantModel === null) return 'assistant'
  return 'project'
}
```

`frontend/src/setup/Setup.tsx` (replace the whole file):

```tsx
import { useState, type ReactNode } from 'react'
import { Check } from 'lucide-react'

import { api } from '../api/client'
import { errorMessage } from '../api/errorMessage'
import type { ModelPayload } from '../api/runTypes'
import { ModelForm } from '../settings/ModelForm.tsx'
import { useAppStore } from '../store/appStore'
import { useToastStore } from '../store/toastStore'
import { useUserStore } from '../store/userStore'
import { setupStep, type SetupStep } from './setup'

const ORDER: readonly SetupStep[] = ['model', 'assistant', 'project']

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

/**
 * SPEC §14: add one model, test the connection, choose the Assistant's
 * model (the user's own setting, R2), then create the first project and land
 * on its empty canvas with the Assistant greeting. Three numbered steps on
 * one screen.
 */
export function Setup({ onOpen, onSkip }: { onOpen: (projectId: string) => void; onSkip: () => void }) {
  const models = useAppStore((s) => s.models)
  const reloadModels = useAppStore((s) => s.reloadModels)
  const assistantModel = useUserStore((s) => s.settings?.assistant_model ?? null)
  const patchUser = useUserStore((s) => s.patch)
  const pushToast = useToastStore((s) => s.push)
  const step = setupStep(models, assistantModel)
  const [test, setTest] = useState<string | null>(null)
  const [assistant, setAssistant] = useState<string>(models[0]?.label ?? '')
  const [projectName, setProjectName] = useState('first-project')

  const stateOf = (which: SetupStep): StepState => {
    const at = ORDER.indexOf(which)
    const now = ORDER.indexOf(step)
    return at < now ? 'done' : at === now ? 'current' : 'later'
  }

  const addModel = async (payload: ModelPayload) => {
    try {
      await api.createModel(payload)
      await reloadModels()
      // `toModelPayload` always sets the label; the type marks every
      // request field optional.
      setAssistant(payload.label ?? '')
    } catch (failure) {
      pushToast({ kind: 'error', message: errorMessage(failure) })
    }
  }

  const testConnection = async (label: string) => {
    setTest('Testing…')
    try {
      const result = await api.testModel(label)
      setTest(`OK: ${result.latency_ms} ms · ${result.model} · replied “${result.sample}”`)
    } catch (failure) {
      // A failed test does not stop the next step: a user with no network can
      // finish setup and test again in Settings.
      setTest(`${errorMessage(failure)} You can continue, and test again in Settings.`)
    }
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
      <p className="setup-lead">Three steps. Then you see an empty canvas and the Assistant.</p>
      <ol className="setup-steps">
        <Step
          number={1}
          title="Add a model"
          state={stateOf('model')}
          summary={
            <>
              <ul className="setup-models">
                {models.map((model) => (
                  <li key={model.label}>
                    <span className="setup-model-name">{model.label}</span>
                    <span className="setup-model-detail">{model.model}</span>
                    <button type="button" className="wc-btn" onClick={() => void testConnection(model.label)}>
                      Test connection
                    </button>
                  </li>
                ))}
              </ul>
              {test && (
                <p className="setup-test" aria-live="polite">
                  {test}
                </p>
              )}
            </>
          }
        >
          {/* With no model yet, the form's Cancel is the way out of step 1. */}
          <ModelForm mode="create" initial={null} onSubmit={addModel} onCancel={onSkip} />
        </Step>

        <Step
          number={2}
          title="Choose the Assistant’s model"
          state={stateOf('assistant')}
          summary={<p className="setup-summary">The Assistant uses {assistantModel}.</p>}
        >
          <label className="setup-field">
            <span>Assistant model</span>
            <select value={assistant} onChange={(event) => setAssistant(event.target.value)}>
              <option value="">Choose a model</option>
              {models.map((model) => (
                <option key={model.label} value={model.label}>
                  {model.label}
                </option>
              ))}
            </select>
          </label>
          <div className="setup-actions">
            <button
              type="button"
              className="wc-btn primary lg"
              disabled={!assistant}
              onClick={() => void patchUser({ assistant_model: assistant })}
            >
              Use this model
            </button>
          </div>
        </Step>

        <Step number={3} title="Create your first project" state={stateOf('project')} summary={null}>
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
      <button type="button" className="link setup-skip" onClick={onSkip}>
        Skip setup
      </button>
    </main>
  )
}
```

`frontend/src/App.tsx`:

- Line 9 becomes `import { SettingsSheet, type SectionId } from './settings/SettingsSheet'`; after line 25 add `import { useUserStore } from './store/userStore'`.
- Replace lines 30-51 (`FirstRunBar`):

```tsx
/**
 * The way into Settings before a project opens (SPEC §14). Also says the one
 * thing a first-run user cannot guess: that this user has no Assistant model
 * yet. Reads the user store; `App` loads it on mount.
 */
function FirstRunBar({ onOpenSettings }: { onOpenSettings: () => void }) {
  const settings = useUserStore((s) => s.settings)

  return (
    <div className="first-run">
      <button type="button" onClick={() => onOpenSettings()}>
        Settings
      </button>
      {settings !== null && settings.assistant_model === null && (
        <span className="first-run-hint">You have no Assistant model yet. Choose one in Settings.</span>
      )}
    </div>
  )
}
```

- In `App()`: after `const [showSettings, setShowSettings] = useState(false)` add `const [settingsSection, setSectionId] = useState<SectionId>('appearance')`; after `const appLoaded = useAppStore((s) => s.loaded)` add:

```ts
  const loadUser = useUserStore((s) => s.load)
  const userSettings = useUserStore((s) => s.settings)
```

- Replace `openSettings` (lines 79-82):

```ts
  const openSettings = useCallback((section: SectionId = 'appearance') => {
    settingsOpener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setSectionId(section)
    setShowSettings(true)
  }, [])
```

- Replace lines 97-109 (the load effect and `decided`):

```ts
  useEffect(() => {
    void loadApp()
    void loadUser()
  }, [loadApp, loadUser])

  // BUG-029: a latch, not a derivation (see `setup.ts`). Adjusted during
  // render (React's pattern for state that follows a store value).
  const decided = decideSetup(
    setupPhase,
    appLoaded && userSettings !== null,
    models,
    userSettings?.assistant_model ?? null,
  )
  if (decided !== setupPhase) setSetupPhase(decided)
```

  and delete `const appSettings = useAppStore((s) => s.settings)` (line 69; nothing reads it now).

- Replace lines 164-185 (`settingsOverlay`):

```tsx
  // Settings is a sheet over a scrim, never a screen of its own: the shell,
  // the file windows (and any unsaved draft in one) and the socket all stay
  // mounted beneath it. What lies beneath is `inert` (BUG-032).
  const settingsOverlay = showSettings && (
    <div ref={settingsRef} className="settings-scrim" role="dialog" aria-modal="true" aria-label="Settings" tabIndex={-1}>
      <SettingsSheet
        initialSection={settingsSection}
        onClose={() => {
          setShowSettings(false)
          void loadApp()
        }}
      />
    </div>
  )
```

- Lines 232-234 (the header's Settings button) become `<button type="button" onClick={() => openSettings()}>`.

- The panels get `openSettings` itself, with a section where a button names one. `frontend/src/shell/Layout.tsx:45` becomes `onOpenSettings: (section?: SectionId) => void` (import `type SectionId` from `'../settings/SettingsSheet'`); the same type replaces `() => void` for `onOpenSettings` in `Inspector.tsx:160`, `AgentSettings.tsx:33`, `AssistantPanel.tsx:24` and `Greeting.tsx:3`. A button must not hand its click event to `onOpenSettings`, so:
  - `frontend/src/assistant/Greeting.tsx:14` becomes `<button type="button" className="link" onClick={() => onOpenSettings('assistant')}>Choose one in Settings</button>`;
  - `frontend/src/inspector/AgentSettings.tsx:213` becomes `<button type="button" className="link" onClick={() => onOpenSettings('models')}>`.

Check: `grep -rn "onClick={onOpenSettings}" src` prints nothing; `grep -rn "settings/Settings'\|getMemory\|saveMemory\|appSettings\b" src` prints nothing; `grep -rn "assistant_model" src --include=*.tsx --include=*.ts | grep -v "generated.ts"` lists only `userTypes`-based reads (`userStore`, `App.tsx`, `AssistantPanel.tsx`, `AssistantSection.tsx`, `Setup.tsx`, tests).

- [ ] **Step 8: Styles**

In `frontend/src/app.css`:

8a. Delete these rule blocks (section "Settings screen"): `.settings-overlay`, `.settings-overlay:focus`, `.settings`, `.settings-header`, `.settings-header h1`, `.settings-section`, `.settings-section h2`, `.settings-section h3`, `.model-row`, `.model-row-main`, `.model-row-label`, `.model-row-detail, .model-row-key`. Change the selector lists: `.model-row-actions, .model-form-actions, .model-form-row` → `.model-form-actions, .model-form-row`; `.settings-keys, .settings-masking` → `.settings-keys`; `.settings-keys legend, .settings-masking legend` → `.settings-keys legend`; `.agent-settings-heading, .settings-section h3` (section "Panels") → `.agent-settings-heading`; `.app-shell > header button, .first-run button, .settings-header > button` (section "App shell") → `.app-shell > header button, .first-run button`. Keep every other `.settings-*` rule: the inspector, the Environment panel, the Run dialog and `ModelForm` use them.

8b. Add at the top of section "Settings screen" (rename its heading comment to `/* -- Settings sheet (SPEC §4, SettingsSheet.md) ----------------------------- */`):

```css
/* Settings covers the shell, never replaces it: the shell and the file
   windows stay mounted beneath it. Above the windows, below the toasts. */
.settings-scrim {
  position: fixed;
  inset: 0;
  z-index: var(--z-overlay);
  display: grid;
  place-items: center;
  padding: var(--space-7);
  background: var(--scrim);
}

/* Focused by script when it opens (BUG-032); its controls keep their rings. */
.settings-scrim:focus {
  outline: none;
}

.settings-sheet {
  display: grid;
  grid-template-columns: 200px minmax(0, 1fr);
  width: min(880px, 100%);
  height: min(640px, 100%);
  overflow: hidden;
  border-radius: var(--radius-panel);
  box-shadow: var(--shadow-dialog);
  background: var(--surface-1);
}

.settings-sidebar {
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: var(--space-5) var(--space-2);
  border-right: 1px solid var(--hairline);
}

.settings-nav {
  display: flex;
  flex-direction: column;
  gap: 1px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.settings-nav-item {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  width: 100%;
  height: var(--size-row);
  min-height: 0;
  padding: 0 var(--space-4);
  border: 0;
  border-radius: var(--radius-control);
  color: var(--text-primary);
  text-align: left;
}

.settings-nav-item .lucide {
  width: var(--size-icon);
  height: var(--size-icon);
  color: var(--text-secondary);
}

.settings-nav-item[aria-current='true'],
.settings-nav-item[aria-current='true']:hover:not(:disabled) {
  background: var(--accent-fill);
  color: var(--text-on-accent);
}

.settings-nav-item[aria-current='true'] .lucide {
  color: var(--text-on-accent);
}

/* The signed-in user and Sign out: Phase 10 fills this slot (R24). */
.settings-sidebar-foot {
  margin-top: auto;
  min-height: var(--size-row);
}

.settings-main {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
  min-width: 0;
  min-height: 0;
  overflow: auto;
  padding: var(--space-7);
}

.settings-main-head {
  display: flex;
  align-items: center;
  gap: var(--space-4);
}

.settings-main-head h1 {
  flex: 1;
  margin: 0;
  font-family: var(--font-display);
  font-size: var(--fs-heading);
  line-height: 1.27;
}

/* Grouped rows (FormGroup.md): a surface-2 card on a surface-1 sheet. */
.form-group-title {
  margin: 0 0 calc(-1 * var(--space-3)) var(--space-5);
  font-size: var(--fs-secondary);
  font-weight: 600;
  color: var(--text-secondary);
}

.form-group {
  margin: 0;
  padding: 0;
  list-style: none;
  background: var(--surface-2);
  border: 1px solid var(--hairline);
  border-radius: var(--radius-node);
  overflow: hidden;
}

.form-row {
  display: flex;
  align-items: center;
  gap: var(--space-5);
  min-height: 36px;
  padding: var(--space-2) var(--space-5);
  box-sizing: border-box;
}

.form-row + .form-row {
  border-top: 1px solid var(--hairline);
}

.form-label {
  flex: 1;
  min-width: 0;
  color: var(--text-primary);
}

.form-help {
  display: block;
  font-size: var(--fs-secondary);
  color: var(--text-secondary);
}

.form-row input:not([type='checkbox']):not([type='radio']),
.form-row select {
  width: 180px;
  min-height: var(--size-control-large);
  font-variant-numeric: tabular-nums;
}

.form-note {
  margin: 0;
  font-size: var(--fs-secondary);
  color: var(--text-secondary);
}

.form-problem {
  margin: 0;
  font-size: var(--fs-secondary);
  color: var(--status-danger);
}

.form-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-4);
}

/* The six accent swatches (AppearanceSettings.md). */
.swatches {
  display: flex;
  gap: var(--space-4);
}

.swatch {
  display: grid;
  place-items: center;
  width: 20px;
  height: 20px;
  min-height: 0;
  padding: 0;
  border: 0;
  border-radius: 50%;
}

.swatch[aria-checked='true'] {
  outline: var(--focus-width) solid var(--hairline-strong);
  outline-offset: var(--focus-offset);
}

.swatch[aria-checked='true']::after {
  content: '';
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-on-accent);
}

.swatch:focus-visible {
  outline: var(--focus-width) solid var(--accent-ring);
  outline-offset: var(--focus-offset);
}

.swatch-blue,
.swatch-blue:hover:not(:disabled) {
  background: var(--accent-blue-fill);
}

.swatch-purple,
.swatch-purple:hover:not(:disabled) {
  background: var(--accent-purple-fill);
}

.swatch-pink,
.swatch-pink:hover:not(:disabled) {
  background: var(--accent-pink-fill);
}

.swatch-orange,
.swatch-orange:hover:not(:disabled) {
  background: var(--accent-orange-fill);
}

.swatch-green,
.swatch-green:hover:not(:disabled) {
  background: var(--accent-green-fill);
}

.swatch-graphite,
.swatch-graphite:hover:not(:disabled) {
  background: var(--accent-graphite-fill);
}

/* Settings → Models: one row for each entry in a form-group card. */
.model-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2) var(--space-5);
  padding: var(--space-4) var(--space-5);
}

.model-row + .model-row {
  border-top: 1px solid var(--hairline);
}

.model-row-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}

.model-row-label {
  font-weight: 600;
}

.model-row-detail {
  font-size: var(--fs-secondary);
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.model-row-actions {
  display: flex;
  gap: var(--space-3);
}

.model-row > .test-result,
.model-row > .model-form,
.model-row > .settings-inuse {
  flex-basis: 100%;
}

.model-new {
  padding: var(--space-5);
}
```

8c. Replace the whole section "First-run setup" (from `/* -- First-run setup` to the line before `/* -- "Open in VS Code"`) with:

```css
/* -- First-run setup (SPEC §14, FirstRunSetup.md) ------------------------- */

.setup {
  max-width: 640px;
  margin: 0 auto;
  padding: var(--space-8) var(--space-7);
}

.setup-heading {
  margin: 0;
  font-family: var(--font-display);
  font-size: var(--fs-heading);
  line-height: 1.27;
}

.setup-lead {
  margin: var(--space-2) 0 var(--space-6);
  color: var(--text-secondary);
}

.setup-steps {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  margin: 0;
  padding: 0;
  list-style: none;
}

.setup-step {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  gap: var(--space-3) var(--space-5);
  padding: var(--space-5);
  background: var(--surface-2);
  border: 1px solid var(--hairline);
  border-radius: var(--radius-node);
}

.setup-step-later {
  background: transparent;
}

.setup-step-num {
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  box-sizing: border-box;
  border: 1.5px solid var(--text-tertiary);
  border-radius: 50%;
  font-size: var(--fs-secondary);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--text-secondary);
}

.setup-step-current .setup-step-num {
  border-color: var(--accent-ring);
  color: var(--accent-text);
}

.setup-step-done .setup-step-num {
  background: var(--status-success);
  border-color: var(--status-success);
  color: var(--surface-2);
}

.setup-step-num .lucide {
  width: 14px;
  height: 14px;
}

.setup-step-title {
  margin: 0;
  font-size: var(--fs-body);
  line-height: 22px;
}

.setup-step-body {
  grid-column: 2;
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.setup-models {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.setup-models li {
  display: flex;
  align-items: center;
  gap: var(--space-4);
}

.setup-model-name {
  font-weight: 600;
}

.setup-model-detail {
  flex: 1;
  color: var(--text-secondary);
}

.setup-test,
.setup-summary {
  margin: 0;
  font-size: var(--fs-secondary);
  color: var(--text-secondary);
}

.setup-field {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.setup-field > span {
  font-size: var(--fs-secondary);
  font-weight: 600;
  color: var(--text-secondary);
}

.setup-field input,
.setup-field select {
  min-height: var(--size-control-large);
}

.setup-actions {
  display: flex;
  align-items: center;
  gap: var(--space-4);
}

.setup-actions .link {
  flex: 0 0 auto;
}

.setup-skip {
  display: block;
  margin-top: var(--space-6);
}
```

Checks (each prints nothing): `grep -n "settings-overlay\|settings-section\|settings-header\|settings-masking\|setup-step-active\|\.settings {" src/app.css`.

- [ ] **Step 9: Run the tests**

Run: `cd frontend && npx vitest run src/store/userStore.test.ts src/settings src/setup src/api/client.test.ts src/assistant/AssistantPanel.test.tsx src/App.test.tsx` → PASS.
Then `npm test` → PASS, `npm run lint` → no error, `npm run build` → succeeds, `npm run e2e` → PASS (the e2e backend sets the Assistant model for user `local` through `UserConfigStore` since Task 2, so the setup screen does not show).

Manual check in `npm run dev`: Settings opens as a sheet; Appearance → Dark, Purple, Larger apply at once and survive a reload; Escape closes the sheet; a new browser profile shows the same appearance after load.

- [ ] **Step 10: Commit**

```bash
git add -A frontend/src
git commit -m "9: user settings store, Settings sheet with Appearance, model prices, Setup on the user's Assistant model" \
  -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
